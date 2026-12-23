"""Regression: an exhausted UpToDate article quota must surface 402, not a fake "no evidence"."""
from io import StringIO
from types import SimpleNamespace

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase, override_settings

from apps.ai_lab import test_reference_index as fixtures
from apps.billing import services as billing_services
from apps.billing.models import PlanFeature, UsageRecord
from apps.core.exceptions import PlatformAPIError
from .models import RetrievalGeneration
from .retrieval import HybridRetriever


class QuotaExhaustionRegressionTests(TestCase):
    databases = "__all__"
    setUp_source = fixtures.ReferenceIndexTests.setUp
    write_article = fixtures.ReferenceIndexTests.write_article
    add_title = fixtures.ReferenceIndexTests.add_title
    build_reference = fixtures.ReferenceIndexTests.build

    def setUp(self):
        self.setUp_source()
        self.write_article(
            "3851",
            fixtures.html(
                "Dosing: Pediatric",
                "Nocturnal enuresis: original pediatric source qualifications and regimen.",
            ),
            title="Pediatric reference",
        )
        self.add_title("3852")
        self.write_article(
            "3852",
            fixtures.html(
                "Dosing: Adult",
                "Nocturnal enuresis: original adult source qualifications and regimen.",
            ),
            title="Adult reference",
        )
        self.build_reference()
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        self.user = get_user_model().objects.create_user(
            username="quota@example.com", email="quota@example.com", password="x"
        )

    def request(self):
        return SimpleNamespace(user=self.user)

    def exhaust_uptodate(self, *, used_item="already-opened"):
        PlanFeature.objects.filter(plan__is_free=True, feature__key="uptodate").update(
            limit=1, period="day"
        )
        period = billing_services.effective_features(self.user)["uptodate"]["period"]
        UsageRecord.objects.create(
            user=self.user,
            feature_key="uptodate",
            period=period,
            period_start=billing_services.period_start(period),
            item_key=used_item,
        )

    @override_settings(BILLING_ENFORCEMENT_ENABLED=True)
    def test_exhausted_uptodate_quota_raises_402(self):
        self.exhaust_uptodate()
        retriever = HybridRetriever(self.request(), generation=self.generation)
        with self.assertRaises(PlatformAPIError) as caught:
            retriever.search("nocturnal enuresis", audience="pediatric", intent="dose")
        error = caught.exception
        self.assertEqual(error.code, "QUOTA_EXCEEDED")
        self.assertEqual(error.status_code, 402)
        self.assertEqual(error.details.get("feature"), "uptodate")
        self.assertEqual(error.details.get("limit"), 1)

    @override_settings(BILLING_ENFORCEMENT_ENABLED=True)
    def test_already_opened_article_stays_searchable_when_quota_is_full(self):
        self.exhaust_uptodate(used_item="3851")
        retriever = HybridRetriever(self.request(), generation=self.generation)
        passages, _ = retriever.search("nocturnal enuresis", audience="pediatric", intent="dose")
        self.assertTrue(passages)
        self.assertEqual({passage.article_id for passage in passages}, {"3851"})
