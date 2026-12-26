"""Load-test accounts are operational fixtures: they can be deleted cleanly
and never mix with real learners in the admin panels or credit reports."""

import io
import uuid
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from apps.ai_wallet.models import CreditEntry, CreditReservation, CreditSettings, CreditWallet
from apps.accounts.serializers import RegisterSerializer

from . import loadtest

User = get_user_model()


class DeleteLoadtestAccountsCommandTests(TestCase):
    def make_wallet(self, user, amount="100"):
        wallet = CreditWallet.objects.create(owner=user, balance=Decimal(amount), initial_awarded=True)
        CreditEntry.objects.create(
            wallet=wallet, source_key=f"initial:{wallet.pk}", kind="initial",
            amount=Decimal(amount), balance_after=Decimal(amount),
        )
        CreditReservation.objects.create(
            id=uuid.uuid4(), wallet=wallet, input_cost_usd=Decimal("0"), output_cost_usd=Decimal("0"),
            embedding_cost_usd=Decimal("0"), charged=Decimal("0"),
        )
        return wallet

    def test_command_deletes_only_the_exact_range_and_its_wallet(self):
        real = User.objects.create_user("real_learner")
        first = User.objects.create_user("loadtest_1")
        second = User.objects.create_user("loadtest_2")
        outside = User.objects.create_user("loadtest_999")
        similar = User.objects.create_user("loadtest_1_extra")
        wallet = self.make_wallet(first)
        self.make_wallet(real)

        out = io.StringIO()
        call_command("delete_loadtest_accounts", first=1, last=2, stdout=out)

        self.assertFalse(User.objects.filter(pk__in=[first.pk, second.pk]).exists())
        self.assertTrue(User.objects.filter(pk=real.pk).exists())
        self.assertTrue(User.objects.filter(pk=outside.pk).exists())
        self.assertTrue(User.objects.filter(pk=similar.pk).exists())
        self.assertFalse(CreditWallet.objects.filter(pk=wallet.pk).exists())
        self.assertFalse(CreditEntry.objects.filter(wallet_id=wallet.pk).exists())
        self.assertFalse(CreditReservation.objects.filter(wallet_id=wallet.pk).exists())
        self.assertTrue(CreditWallet.objects.filter(owner=real).exists())
        self.assertIn("Deleted 2", out.getvalue())

    def test_dry_run_changes_nothing(self):
        user = User.objects.create_user("loadtest_1")
        out = io.StringIO()
        call_command("delete_loadtest_accounts", dry_run=True, stdout=out)
        self.assertTrue(User.objects.filter(pk=user.pk).exists())
        self.assertIn("Would delete: loadtest_1", out.getvalue())

    def test_staff_account_is_skipped(self):
        staff = User.objects.create_user("loadtest_1", is_staff=True)
        out = io.StringIO()
        call_command("delete_loadtest_accounts", first=1, last=1, stdout=out)
        self.assertTrue(User.objects.filter(pk=staff.pk).exists())
        self.assertIn("Skipped staff/superuser", out.getvalue())


class LoadtestPanelIsolationTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser(
            username="root", email="root@example.com", password="pw-123456",
        )
        self.client.force_login(self.admin)
        self.real = User.objects.create_user("real_learner", email="real@example.com")
        self.load = User.objects.create_user("loadtest_5", email="loadtest_5@example.com")
        CreditSettings.objects.update_or_create(pk=1, defaults={"initial_credits": 0})
        self.real_wallet = CreditWallet.objects.create(owner=self.real, balance=Decimal("25"))
        self.load_wallet = CreditWallet.objects.create(owner=self.load, balance=Decimal("100"))
        # An older usage row counts for real users only.
        CreditReservation.objects.create(
            id=uuid.uuid4(), wallet=self.load_wallet, input_cost_usd=Decimal("0"),
            output_cost_usd=Decimal("0"), embedding_cost_usd=Decimal("0"), charged=Decimal("0"),
        )

    def test_users_panel_hides_loadtest_accounts(self):
        page = self.client.get(reverse("console:users"))
        self.assertContains(page, "real@example.com")
        self.assertNotContains(page, "loadtest_5")
        exported = self.client.get(reverse("console:users_export"))
        body = exported.content.decode()
        self.assertIn("real@example.com", body)
        self.assertNotIn("loadtest_5@example.com", body)

    def test_search_credit_dashboard_hides_loadtest_wallets_and_usage(self):
        page = self.client.get(reverse("ai_wallet_admin:dashboard"))
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page.context["wallet_count"], 1)
        self.assertEqual(page.context["usage"]["searches"], 0)
        self.assertNotContains(page, "loadtest_5")

    def test_registration_refuses_the_reserved_prefix(self):
        serializer = RegisterSerializer(data={
            "name": "Test User",
            "email": "loadtest_1@example.com",
            "password": "SI_SECRET_PASSWORD_8N7T2Q4M",
            "password_confirm": "SI_SECRET_PASSWORD_8N7T2Q4M",
        })
        self.assertFalse(serializer.is_valid())
        self.assertIn("name", serializer.errors)

    def test_helper_recognises_only_the_configured_prefix(self):
        self.assertTrue(loadtest.is_loadtest_username("loadtest_1"))
        self.assertFalse(loadtest.is_loadtest_username("alice"))
        self.assertFalse(loadtest.is_loadtest_username(None))
