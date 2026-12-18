from datetime import timedelta
from decimal import Decimal
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import LearnerProfile

from . import services
from .forms import CampaignForm, CustomerClubSettingsForm
from .models import (
    CustomerClubCampaign,
    CustomerClubDelivery,
    CustomerClubMember,
    CustomerClubSettings,
)

User = get_user_model()


def make_member(username, phone, *, first="", last="", display="", active=True, verified=True):
    user = User.objects.create_user(
        username=username, password="Test-Pass-123", first_name=first, last_name=last,
        is_active=active,
    )
    profile = LearnerProfile.objects.create(
        user=user,
        phone=phone,
        phone_verified_at=timezone.now() if verified else None,
        display_name=display,
    )
    return profile, CustomerClubMember.objects.get(profile=profile)


@override_settings(SMSIR_API_KEY="", SMSIR_LINE_NUMBER="", SMSIR_BULK_URL="https://api.sms.ir/v1/send/bulk")
class CustomerClubMemberTests(TestCase):
    def test_phone_profile_is_enrolled_with_first_and_last_name(self):
        profile, member = make_member("sara", "09121234567", first="Sara", last="Ahmadi")
        self.assertEqual(member.phone, "09121234567")
        self.assertEqual((member.first_name, member.last_name), ("Sara", "Ahmadi"))
        self.assertEqual(member.full_name, "Sara Ahmadi")
        self.assertTrue(member.is_active)
        self.assertEqual(member.user, profile.user)

    def test_display_name_is_split_when_user_name_is_empty(self):
        _, member = make_member("reza", "09121234568", display="Reza Karimi")
        self.assertEqual((member.first_name, member.last_name), ("Reza", "Karimi"))

    def test_profile_without_phone_is_not_enrolled(self):
        user = User.objects.create_user(username="emailuser", email="a@example.com", password="Test-Pass-123")
        LearnerProfile.objects.create(user=user, display_name="No Phone")
        self.assertFalse(CustomerClubMember.objects.filter(profile__user=user).exists())

    def test_name_update_propagates_to_the_member(self):
        profile, member = make_member("n1", "09121234569", first="Old", last="Name")
        user = profile.user
        user.first_name, user.last_name = "New", "Person"
        user.save(update_fields=["first_name", "last_name"])
        member.refresh_from_db()
        self.assertEqual((member.first_name, member.last_name), ("New", "Person"))

    def test_sync_backfills_members_created_before_the_club(self):
        profile, _ = make_member("backfill", "09121234570", first="Back", last="Fill")
        CustomerClubMember.objects.filter(profile=profile).delete()
        self.assertFalse(CustomerClubMember.objects.filter(profile=profile).exists())
        services.sync_members()
        member = CustomerClubMember.objects.get(profile=profile)
        self.assertEqual(member.full_name, "Back Fill")

    def test_inactive_user_is_not_a_recipient(self):
        _, active = make_member("active1", "09121234571", first="A", last="B")
        _, inactive = make_member("inactive1", "09121234572", first="C", last="D", active=False)
        recipients = services.recipients()
        self.assertIn(active, recipients)
        self.assertNotIn(inactive, recipients)
        inactive.is_active = False
        inactive.save(update_fields=["is_active"])
        self.assertNotIn(inactive, services.recipients())


@override_settings(SMSIR_API_KEY="env-key", SMSIR_LINE_NUMBER="30004505000017")
class CustomerClubSettingsTests(TestCase):
    def test_environment_fallback_when_panel_fields_are_blank(self):
        config = services.current_settings()
        self.assertEqual(config.effective_api_key, "env-key")
        self.assertEqual(config.effective_line_number, 30004505000017)
        self.assertFalse(config.enabled)
        self.assertIn("فعال نشده", services.configuration_problem(config))

    def test_panel_values_override_environment(self):
        config = services.current_settings()
        config.api_key = "panel-key"
        config.line_number = 30004505000018
        config.enabled = True
        config.save()
        self.assertEqual(config.effective_api_key, "panel-key")
        self.assertEqual(config.effective_line_number, 30004505000018)
        self.assertEqual(services.configuration_problem(config), "")

    def test_settings_form_keeps_stored_key_when_field_is_blank(self):
        config = services.current_settings()
        config.api_key = "stored-key"
        config.line_number = 123456789
        config.save()
        form = CustomerClubSettingsForm({"enabled": "on", "api_key": "", "line_number": ""}, instance=config)
        self.assertTrue(form.is_valid(), form.errors)
        saved = form.save()
        self.assertEqual(saved.api_key, "stored-key")
        self.assertEqual(saved.line_number, 123456789)
        self.assertTrue(saved.enabled)

    @override_settings(SMSIR_API_KEY="", SMSIR_LINE_NUMBER="")
    def test_enabling_requires_key_and_line(self):
        config = services.current_settings()
        config.api_key = ""
        config.line_number = None
        config.save()
        form = CustomerClubSettingsForm({"enabled": "on", "api_key": "", "line_number": ""}, instance=config)
        self.assertFalse(form.is_valid())
        self.assertIn("api_key", form.errors)
        self.assertIn("line_number", form.errors)


@override_settings(SMSIR_API_KEY="env-key", SMSIR_LINE_NUMBER="30004505000017")
class CustomerClubCampaignTests(TestCase):
    def setUp(self):
        self.config = services.current_settings()
        self.config.enabled = True
        self.config.api_key = "panel-key"
        self.config.line_number = 30004505000017
        self.config.save()
        self.admin = User.objects.create_superuser("admin", "admin@example.com", "Test-Pass-123")

    def test_send_records_per_recipient_status_and_cost(self):
        _, a = make_member("a1", "09121234571", first="A", last="One")
        _, b = make_member("b1", "09121234572", first="B", last="Two")
        _, c = make_member("c1", "09121234573", first="C", last="Three")
        response = {"packId": "pack-1", "messageIds": [101, 0, None], "cost": 3.0}
        with patch("apps.customer_club.services._request_json", return_value=response) as request:
            campaign = services.create_and_send_campaign(
                title="Sale", message_text="تخفیف ویژه", created_by=self.admin,
            )
        self.assertEqual(request.call_count, 1)
        args, kwargs = request.call_args
        self.assertEqual(kwargs["api_key"], "panel-key")
        self.assertEqual(args[0], "https://api.sms.ir/v1/send/bulk")
        payload = kwargs["payload"]
        self.assertEqual(payload["lineNumber"], 30004505000017)
        self.assertEqual(payload["messageText"], "تخفیف ویژه")
        self.assertEqual(payload["mobiles"], ["09121234571", "09121234572", "09121234573"])
        self.assertNotIn("sendDateTime", payload)
        campaign.refresh_from_db()
        self.assertEqual(campaign.status, CustomerClubCampaign.STATUS_PARTIAL)
        self.assertEqual(campaign.total_count, 3)
        self.assertEqual(campaign.sent_count, 1)
        self.assertEqual(campaign.failed_count, 2)
        self.assertEqual(campaign.cost, Decimal("3.00"))
        self.assertEqual(campaign.provider_pack_ids, ["pack-1"])
        deliveries = {d.phone: d for d in campaign.deliveries.all()}
        self.assertEqual(deliveries[a.phone].status, CustomerClubDelivery.STATUS_SENT)
        self.assertEqual(deliveries[a.phone].provider_message_id, "101")
        self.assertEqual(deliveries[b.phone].status, CustomerClubDelivery.STATUS_BLACKLISTED)
        self.assertEqual(deliveries[c.phone].status, CustomerClubDelivery.STATUS_INVALID)
        a.refresh_from_db()
        b.refresh_from_db()
        self.assertIsNotNone(a.last_sms_at)
        self.assertIsNone(b.last_sms_at)

    def test_batches_are_limited_to_one_hundred(self):
        _, a = make_member("m1", "09121000001", first="A", last="B")
        _, b = make_member("m2", "09121000002", first="A", last="B")
        _, c = make_member("m3", "09121000003", first="A", last="B")
        def respond(url, **kwargs):
            mobiles = kwargs["payload"]["mobiles"]
            return {"packId": f"p{len(mobiles)}", "messageIds": list(range(1, len(mobiles) + 1)), "cost": len(mobiles)}
        with patch("apps.customer_club.services.BATCH_SIZE", 2), \
                patch("apps.customer_club.services._request_json", side_effect=respond) as request:
            campaign = services.create_and_send_campaign(message_text="سلام", created_by=self.admin)
        self.assertEqual(request.call_count, 2)
        self.assertEqual([len(call.kwargs["payload"]["mobiles"]) for call in request.call_args_list], [2, 1])
        campaign.refresh_from_db()
        self.assertEqual(campaign.sent_count, 3)
        self.assertEqual(campaign.status, CustomerClubCampaign.STATUS_SENT)

    def test_provider_error_marks_deliveries_failed(self):
        make_member("e1", "09121234581", first="E", last="One")
        make_member("e2", "09121234582", first="E", last="Two")
        with patch("apps.customer_club.services._request_json", side_effect=services.SmsIrError("اعتبار کافی نیست")):
            campaign = services.create_and_send_campaign(message_text="سلام", created_by=self.admin)
        campaign.refresh_from_db()
        self.assertEqual(campaign.status, CustomerClubCampaign.STATUS_FAILED)
        self.assertEqual(campaign.sent_count, 0)
        self.assertEqual(campaign.failed_count, 2)
        self.assertIn("اعتبار کافی نیست", campaign.error)
        self.assertTrue(all(d.status == CustomerClubDelivery.STATUS_FAILED for d in campaign.deliveries.all()))

    def test_selected_members_only_and_disabled_club_is_refused(self):
        _, a = make_member("s1", "09121234591", first="S", last="One")
        _, b = make_member("s2", "09121234592", first="S", last="Two")
        with patch("apps.customer_club.services._request_json", return_value={"messageIds": [1], "cost": 1, "packId": "x"}):
            campaign = services.create_and_send_campaign(
                message_text="سلام", created_by=self.admin, member_ids=[a.pk],
            )
        self.assertEqual(campaign.total_count, 1)
        self.assertEqual([d.phone for d in campaign.deliveries.all()], [a.phone])
        self.config.enabled = False
        self.config.save()
        with self.assertRaises(services.CustomerClubError):
            services.create_and_send_campaign(message_text="سلام", created_by=self.admin)

    def test_scheduled_campaign_passes_send_time_and_sets_scheduled_status(self):
        make_member("sc1", "09121234601", first="S", last="One")
        when = (timezone.now() + timedelta(days=2)).replace(microsecond=0)
        with patch("apps.customer_club.services._request_json", return_value={"messageIds": [9], "cost": 1, "packId": "p"}) as request:
            campaign = services.create_and_send_campaign(
                message_text="سلام", created_by=self.admin, scheduled_at=when,
            )
        self.assertEqual(request.call_args.kwargs["payload"]["sendDateTime"], int(when.timestamp()))
        campaign.refresh_from_db()
        self.assertEqual(campaign.status, CustomerClubCampaign.STATUS_SCHEDULED)
        self.assertEqual(campaign.deliveries.get().status, CustomerClubDelivery.STATUS_SCHEDULED)

    def test_campaign_form_rejects_past_schedule(self):
        form = CampaignForm({
            "title": "t", "message_text": "سلام", "audience": CampaignForm.AUDIENCE_ALL,
            "scheduled_at": "۱۴۰۰/۰۱/۰۱ ۱۰:۰۰",
        })
        self.assertFalse(form.is_valid())
        self.assertIn("scheduled_at", form.errors)


@override_settings(SMSIR_API_KEY="env-key", SMSIR_LINE_NUMBER="30004505000017")
class CustomerClubViewTests(TestCase):
    def setUp(self):
        self.admin = User.objects.create_superuser("clubadmin", "club@example.com", "Test-Pass-123")
        self.config = services.current_settings()
        self.config.enabled = True
        self.config.api_key = "panel-key"
        self.config.line_number = 30004505000017
        self.config.save()
        _, self.member = make_member("v1", "09121234701", first="V", last="One")

    def test_platform_admin_can_open_the_club_page(self):
        self.client.force_login(self.admin)
        response = self.client.get(reverse("customer_club_admin:dashboard"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "باشگاه مشتریان")
        self.assertContains(response, self.member.phone)

    def test_non_admin_cannot_open_the_club_page(self):
        user = User.objects.create_user("plain", password="Test-Pass-123")
        self.client.force_login(user)
        response = self.client.get(reverse("customer_club_admin:dashboard"))
        self.assertEqual(response.status_code, 403)

    def test_anonymous_user_is_sent_to_manage_login(self):
        response = self.client.get(reverse("customer_club_admin:dashboard"))
        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("manage:login"), response["Location"])

    def test_settings_post_saves_and_enables(self):
        self.client.force_login(self.admin)
        response = self.client.post(reverse("customer_club_admin:dashboard"), {
            "form_kind": "settings", "enabled": "on", "api_key": "new-key",
            "line_number": "30004505000099",
        })
        self.assertEqual(response.status_code, 302)
        self.config.refresh_from_db()
        self.assertTrue(self.config.enabled)
        self.assertEqual(self.config.api_key, "new-key")
        self.assertEqual(self.config.line_number, 30004505000099)

    def test_campaign_post_sends_and_redirects_to_detail(self):
        self.client.force_login(self.admin)
        with patch("apps.customer_club.services._request_json",
                   return_value={"messageIds": [555], "cost": 1.0, "packId": "pack-9"}):
            response = self.client.post(reverse("customer_club_admin:dashboard"), {
                "form_kind": "campaign", "title": "کمپین تست", "message_text": "سلام مشتری",
                "audience": "selected", "member": [str(self.member.pk)],
            })
        campaign = CustomerClubCampaign.objects.get()
        self.assertRedirects(response, reverse("customer_club_admin:campaign", args=[campaign.pk]))
        detail = self.client.get(response["Location"])
        self.assertEqual(detail.status_code, 200)
        self.assertContains(detail, "09121234701")
        self.assertContains(detail, "555")

    def test_member_toggle_disables_and_enables(self):
        self.client.force_login(self.admin)
        url = reverse("customer_club_admin:member_toggle", args=[self.member.pk])
        self.client.post(url)
        self.member.refresh_from_db()
        self.assertFalse(self.member.is_active)
        self.client.post(url)
        self.member.refresh_from_db()
        self.assertTrue(self.member.is_active)

    def test_check_credit_reports_balance(self):
        self.client.force_login(self.admin)
        with patch("apps.customer_club.services._request_json", return_value=Decimal("165.5")):
            response = self.client.post(reverse("customer_club_admin:check_credit"), follow=True)
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "165.5")
