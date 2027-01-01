"""Reviewer-side AI: rebuild the lagging language of a pending request, and
bulk approve / bulk sync several requests from the review desk."""

import json
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import caches
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from apps.accounts.models import Role, RoleAssignment
from apps.drugs.models import Ingredient, IngredientProfileSection

from . import ai_assist, services
from .models import AISettings, ReviewEvent, SectionEditRequest

CACHES = {key: {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": "dqc-review-ai-" + key}
          for key in ["default", "throttle", "ai_lab"]}
FIELD = "dosage_and_administration"
FA = "۵۰ میلی‌گرم یک بار در روز."
EN = "50 mg once daily."
REASON = "Filled the missing dosing summary from the label."
RESULT = {"summary_fa": "۵۰ میلی‌گرم روزانه", "summary_en": "50 mg daily", "notes": "ترجمهٔ پیشنهادی"}


@override_settings(ROOT_URLCONF="apps.data_quality_center.tests_urls", CACHES=CACHES)
class ReviewAITests(TestCase):
    def setUp(self):
        caches["throttle"].clear()
        User = get_user_model()
        self.editor = User.objects.create_user("editor", password="pass-123456", is_staff=True)
        self.reviewer = User.objects.create_user("reviewer", password="pass-123456")
        RoleAssignment.objects.create(user=self.reviewer, role=Role.objects.get(key=Role.DATA_QUALITY_REVIEWER))
        self.approver = User.objects.create_user("approver", password="pass-123456", is_superuser=True, is_staff=True)
        self.ingredient = Ingredient.objects.create(name="losartan", rxcui="52175", slug="losartan-52175")
        self.section = IngredientProfileSection.objects.create(
            ingredient=self.ingredient, field=FIELD, raw_text="50 mg once daily; maximum 100 mg.",
            summary_fa="", summary_en="",
        )
        AISettings.objects.create(pk=1, enabled=True, model="fixture-model",
                                  encrypted_api_key=ai_assist.encrypt_key("test-private-api-value"))
        self.req = services.save_draft(self.section, self.editor, summary_fa=FA, summary_en="",
                                       reason=REASON)
        services.submit(self.req, self.editor)
        self.req.refresh_from_db()

    def client_for(self, user):
        client = Client()
        client.force_login(user)
        return client

    def sync(self, user=None, target=None, apply=False, text=""):
        body = {"apply": apply, "text": text}
        if target:
            body["target"] = target
        return self.client_for(user or self.reviewer).post(
            reverse("data_quality_center:review_sync", args=[self.req.pk]),
            json.dumps(body), content_type="application/json",
        )

    # -- which column lags ---------------------------------------------------

    def test_target_follows_the_column_that_changed(self):
        self.assertEqual(ai_assist.sync_target(self.req), "en")  # only fa changed
        self.req.after_en, self.req.after_fa = EN, FA
        self.assertEqual(ai_assist.sync_target(self.req), "fa")  # only en changed
        self.req.after_fa, self.req.after_en = "", ""
        self.assertEqual(ai_assist.sync_target(self.req), "fa")  # empty fa wins

    # -- the service ---------------------------------------------------------

    def test_sync_builds_the_missing_language_and_leaves_the_request_alone(self):
        with patch.object(ai_assist, "provider", return_value=(RESULT, {})):
            run = ai_assist.sync_for_review(self.reviewer, self.req)
        self.assertEqual(run.target, "en")
        self.assertEqual(run.summary_en, RESULT["summary_en"])
        self.assertEqual(run.summary_fa, FA)
        self.req.refresh_from_db()
        self.assertEqual(self.req.after_en, "")
        self.assertEqual(self.req.status, SectionEditRequest.STATUS_PENDING)

    def test_apply_writes_the_column_reruns_checks_and_audits_it(self):
        services.apply_review_sync(self.req, self.reviewer, "en", RESULT["summary_en"])
        self.req.refresh_from_db()
        self.assertEqual(self.req.after_en, RESULT["summary_en"])
        self.assertEqual(self.req.after_fa, FA)
        self.assertTrue(any(c["key"] == "sync" and c["level"] == "ok" for c in self.req.checks))
        event = self.req.events.filter(action=ReviewEvent.AI_SYNCED).get()
        self.assertEqual(event.actor_id, self.reviewer.pk)

    def test_apply_refuses_non_reviewers_and_requests_not_pending(self):
        with self.assertRaises(services.WorkflowError):
            services.apply_review_sync(self.req, self.editor, "en", EN)
        services.approve(self.req, self.approver, "")
        self.req.refresh_from_db()
        with self.assertRaises(services.WorkflowError):
            services.apply_review_sync(self.req, self.reviewer, "en", EN)

    def test_empty_other_language_is_refused_before_calling_the_provider(self):
        self.req.after_fa = ""
        self.req.save(update_fields=["after_fa"])
        with patch.object(ai_assist, "provider") as provider:
            with self.assertRaises(ai_assist.AIError):
                ai_assist.sync_for_review(self.reviewer, self.req, "en")
        provider.assert_not_called()

    # -- the endpoints -------------------------------------------------------

    def test_endpoint_proposes_then_applies(self):
        with patch.object(ai_assist, "provider", return_value=(RESULT, {})):
            res = self.sync()
        self.assertEqual(res.status_code, 200)
        body = res.json()
        self.assertTrue(body["ok"])
        self.assertFalse(body["applied"])
        self.assertEqual(body["target"], "en")
        self.assertEqual(body["text"], RESULT["summary_en"])
        self.assertNotIn("test-private-api-value", res.content.decode())
        res = self.sync(apply=True, target="en", text=RESULT["summary_en"])
        self.assertTrue(res.json()["applied"])
        self.req.refresh_from_db()
        self.assertEqual(self.req.after_en, RESULT["summary_en"])

    def test_endpoint_needs_csrf(self):
        csrf = Client(enforce_csrf_checks=True)
        csrf.force_login(self.reviewer)
        res = csrf.post(reverse("data_quality_center:review_sync", args=[self.req.pk]),
                        json.dumps({"target": "en"}), content_type="application/json")
        self.assertEqual(res.status_code, 403)

    def test_bulk_approve_applies_every_selected_request(self):
        second = Ingredient.objects.create(name="valsartan", rxcui="69749", slug="valsartan-69749")
        section = IngredientProfileSection.objects.create(ingredient=second, field=FIELD,
                                                          raw_text="80 mg daily.", summary_fa="", summary_en="")
        other = services.save_draft(section, self.editor, summary_fa="۸۰ میلی‌گرم روزانه", summary_en="80 mg daily",
                                    reason=REASON)
        services.submit(other, self.editor)
        with patch.object(ai_assist, "provider", return_value=(RESULT, {})) as provider:
            res = self.client_for(self.approver).post(
                reverse("data_quality_center:review_bulk"),
                {"action": "approve", "ids": [self.req.pk, other.pk]}, follow=True,
            )
        self.assertEqual(res.status_code, 200)
        self.req.refresh_from_db()
        other.refresh_from_db()
        self.assertEqual(self.req.status, SectionEditRequest.STATUS_APPROVED)
        self.assertEqual(other.status, SectionEditRequest.STATUS_APPROVED)
        self.assertEqual(provider.call_count, 1)  # only the one-language request needed translation
        self.section.refresh_from_db()
        self.assertEqual(self.section.summary_fa, FA)
        self.assertEqual(self.section.summary_en, RESULT["summary_en"])

    def test_bulk_sync_fills_the_lagging_language_of_each_request(self):
        with patch.object(ai_assist, "provider", return_value=(RESULT, {})):
            res = self.client_for(self.reviewer).post(
                reverse("data_quality_center:review_bulk"),
                {"action": "sync", "ids": [self.req.pk]}, follow=True,
            )
        self.assertEqual(res.status_code, 200)
        self.req.refresh_from_db()
        self.assertEqual(self.req.after_en, RESULT["summary_en"])
        self.assertEqual(self.req.status, SectionEditRequest.STATUS_PENDING)
        self.assertTrue(self.req.events.filter(action=ReviewEvent.AI_SYNCED).exists())

    def test_bulk_approve_names_the_ones_it_could_not_do(self):
        with patch.object(ai_assist, "provider", return_value=(RESULT, {})), \
                patch("apps.data_quality_center.services.approve", side_effect=services.WorkflowError("متن بخش تغییر کرده")):
            res = self.client_for(self.approver).post(
                reverse("data_quality_center:review_bulk"),
                {"action": "approve", "ids": [self.req.pk]}, follow=True,
            )
        text = res.content.decode()
        self.assertIn("انجام نشد", text)
        self.assertIn(f"#{self.req.pk}", text)
        self.req.refresh_from_db()
        self.assertEqual(self.req.status, SectionEditRequest.STATUS_PENDING)
        self.assertEqual(self.req.after_en, "")

    def test_bulk_rejects_an_unknown_action(self):
        res = self.client_for(self.reviewer).post(
            reverse("data_quality_center:review_bulk"), {"action": "nuke", "ids": [self.req.pk]}, follow=True)
        self.assertEqual(res.status_code, 200)
        self.req.refresh_from_db()
        self.assertEqual(self.req.status, SectionEditRequest.STATUS_PENDING)

    def test_auto_apply_builds_and_writes_in_one_call(self):
        with patch.object(ai_assist, "provider", return_value=(RESULT, {})):
            res = self.client_for(self.reviewer).post(
                reverse("data_quality_center:review_sync", args=[self.req.pk]),
                json.dumps({"auto": True, "apply": True}), content_type="application/json",
            )
        self.assertTrue(res.json()["applied"])
        self.assertEqual(res.json()["target"], "en")
        # the desk paints the answer in place, so the reply must carry the
        # written text and the fresh diff for that column
        self.assertEqual(res.json()["text"], RESULT["summary_en"])
        self.assertIn("<ins>50 mg daily</ins>", res.json()["diff"]["en"])
        self.req.refresh_from_db()
        self.assertEqual(self.req.after_en, RESULT["summary_en"])
        self.assertEqual(self.req.after_fa, FA)

    def test_apply_and_approve_writes_the_section(self):
        with patch.object(ai_assist, "provider", return_value=(RESULT, {})):
            res = self.client_for(self.approver).post(
                reverse("data_quality_center:review_sync", args=[self.req.pk]),
                json.dumps({"auto": True, "apply": True, "approve": True}), content_type="application/json",
            )
        self.assertTrue(res.json()["approved"])
        self.req.refresh_from_db()
        self.section.refresh_from_db()
        self.assertEqual(self.req.status, SectionEditRequest.STATUS_APPROVED)
        self.assertEqual(self.section.summary_fa, FA)
        self.assertEqual(self.section.summary_en, RESULT["summary_en"])

    def test_apply_and_approve_needs_the_approval_capability(self):
        with patch.object(ai_assist, "provider", return_value=(RESULT, {})) as provider:
            res = self.client_for(self.reviewer).post(
                reverse("data_quality_center:review_sync", args=[self.req.pk]),
                json.dumps({"auto": True, "apply": True, "approve": True}), content_type="application/json",
            )
        self.assertFalse(res.json()["ok"])
        provider.assert_not_called()
        self.req.refresh_from_db()
        self.assertEqual(self.req.status, SectionEditRequest.STATUS_PENDING)
        self.assertEqual(self.req.after_en, "")

    # -- approval translates the lagging language first ----------------------

    def test_desk_offers_translate_and_approve_only_when_one_language_lags(self):
        page = self.client_for(self.approver).get(reverse("data_quality_center:review"))
        self.assertContains(page, 'id="ai-approve"')
        self.assertContains(page, 'id="ai-sync"')
        self.assertContains(page, "ترجمه با AI و تأیید و اعمال")
        self.req.after_en = EN
        self.req.save(update_fields=["after_en"])
        page = self.client_for(self.approver).get(reverse("data_quality_center:review"))
        self.assertNotContains(page, 'id="ai-approve"')
        self.assertNotContains(page, 'id="ai-sync"')
        self.assertContains(page, "هر دو زبان تغییر کرده‌اند")

    def test_approve_translates_the_changed_persian_then_approves_both(self):
        with patch.object(ai_assist, "provider", return_value=(RESULT, {})) as provider:
            res = self.client_for(self.approver).post(
                reverse("data_quality_center:review_action", args=[self.req.pk]),
                {"action": "approve", "note": ""}, follow=True,
            )
        self.assertEqual(res.status_code, 200)
        provider.assert_called_once()
        self.req.refresh_from_db()
        self.section.refresh_from_db()
        self.assertEqual(self.req.status, SectionEditRequest.STATUS_APPROVED)
        self.assertEqual(self.section.summary_fa, FA)
        self.assertEqual(self.section.summary_en, RESULT["summary_en"])
        self.assertTrue(self.req.events.filter(action=ReviewEvent.AI_SYNCED).exists())
        self.assertTrue(self.req.events.filter(action=ReviewEvent.APPROVED).exists())

    def test_approve_leaves_request_pending_when_translation_fails(self):
        with patch.object(ai_assist, "provider", side_effect=ai_assist.AIError("سرویس در دسترس نیست", "DQC_AI_UNAVAILABLE", 503)):
            res = self.client_for(self.approver).post(
                reverse("data_quality_center:review_action", args=[self.req.pk]),
                {"action": "approve", "note": ""}, follow=True,
            )
        self.assertContains(res, "سرویس در دسترس نیست")
        self.req.refresh_from_db()
        self.section.refresh_from_db()
        self.assertEqual(self.req.status, SectionEditRequest.STATUS_PENDING)
        self.assertEqual(self.req.after_en, "")
        self.assertEqual(self.section.summary_fa, "")
        self.assertEqual(self.section.summary_en, "")
        self.assertFalse(self.req.events.filter(action=ReviewEvent.AI_SYNCED).exists())

    def test_approve_does_not_ask_ai_when_both_languages_changed(self):
        self.req.after_en = EN
        self.req.checks = []
        self.req.save(update_fields=["after_en", "checks"])
        with patch.object(ai_assist, "provider") as provider:
            res = self.client_for(self.approver).post(
                reverse("data_quality_center:review_action", args=[self.req.pk]),
                {"action": "approve", "note": ""}, follow=True,
            )
        self.assertEqual(res.status_code, 200)
        provider.assert_not_called()
        self.req.refresh_from_db()
        self.section.refresh_from_db()
        self.assertEqual(self.req.status, SectionEditRequest.STATUS_APPROVED)
        self.assertEqual(self.section.summary_fa, FA)
        self.assertEqual(self.section.summary_en, EN)

    def test_review_sync_auto_approve_translates_then_approves_both(self):
        with patch.object(ai_assist, "provider", return_value=(RESULT, {})) as provider:
            res = self.client_for(self.approver).post(
                reverse("data_quality_center:review_sync", args=[self.req.pk]),
                json.dumps({"auto": True, "apply": True, "approve": True}), content_type="application/json",
            )
        self.assertTrue(res.json()["approved"])
        provider.assert_called_once()
        self.req.refresh_from_db()
        self.section.refresh_from_db()
        self.assertEqual(self.req.status, SectionEditRequest.STATUS_APPROVED)
        self.assertEqual(self.section.summary_fa, FA)
        self.assertEqual(self.section.summary_en, RESULT["summary_en"])
