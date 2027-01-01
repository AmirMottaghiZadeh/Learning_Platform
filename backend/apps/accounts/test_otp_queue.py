"""The path that hands OTP delivery to the queue.

The request creates and commits the code, then either queues the send (a real
broker) or sends inline (CELERY_TASK_ALWAYS_EAGER, local development and
tests). These tests pin both halves: what the request does, and what the
worker does with the message it receives.
"""

from datetime import timedelta
from unittest import mock

from django.core import mail
from django.core.cache import caches
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from . import sms
from .models import (
    EmailLoginIdentity,
    EmailOneTimeCode,
    OneTimeCode,
    SecurityAuditEvent,
)
from .tasks import send_otp_email_task, send_otp_sms_task

PHONE = "09121234567"


def queued_args(call):
    """The args tuple Celery's ``delay`` handed to ``apply_async``."""
    return call.kwargs.get("args") or call.args[0]


@override_settings(SMS_BACKEND="console", OTP_CODE_LENGTH=5)
class QueuedSmsTests(TestCase):
    def setUp(self):
        caches["throttle"].clear()
        sms.outbox.clear()

    def _row(self, phone=PHONE):
        return OneTimeCode.objects.create(
            phone=phone,
            purpose=OneTimeCode.SIGNUP,
            code_hash="x",
            expires_at=timezone.now() + timedelta(seconds=120),
        )

    @override_settings(CELERY_TASK_ALWAYS_EAGER=False)
    def test_request_queues_the_send_instead_of_calling_the_provider(self):
        with mock.patch("apps.accounts.tasks.send_otp_sms_task.apply_async") as queued:
            res = self.client.post(
                reverse("auth-otp-request"),
                {"phone": PHONE, "purpose": "signup"},
                content_type="application/json",
            )

        self.assertEqual(res.status_code, 200)
        self.assertEqual(sms.outbox, [], "the request must not wait for the provider")
        queued.assert_called_once()
        code_id, phone, code = queued_args(queued.call_args)
        self.assertEqual(phone, PHONE)
        self.assertEqual(len(code), 5)
        self.assertTrue(OneTimeCode.objects.filter(pk=code_id).exists())

    def test_worker_sends_the_code_and_records_it(self):
        row = self._row()

        result = send_otp_sms_task.apply(args=[row.pk, PHONE, "12345"])

        self.assertTrue(result.get())
        self.assertEqual(sms.outbox[-1].code, "12345")
        self.assertTrue(
            SecurityAuditEvent.objects.filter(event_type=SecurityAuditEvent.OTP_SENT).exists()
        )

    def test_worker_skips_a_code_replaced_by_a_newer_one(self):
        row = self._row()
        OneTimeCode.objects.filter(pk=row.pk).update(consumed_at=timezone.now())

        result = send_otp_sms_task.apply(args=[row.pk, PHONE, "12345"])

        self.assertFalse(result.get())
        self.assertEqual(sms.outbox, [])

    @override_settings(OTP_SEND_MAX_RETRIES=0)
    def test_worker_drops_the_row_when_the_provider_keeps_failing(self):
        row = self._row()

        with mock.patch("apps.accounts.tasks.send_code", side_effect=sms.SmsSendError("down")):
            result = send_otp_sms_task.apply(args=[row.pk, PHONE, "12345"])

        self.assertFalse(result.get())
        self.assertFalse(OneTimeCode.objects.filter(pk=row.pk).exists())
        self.assertTrue(
            SecurityAuditEvent.objects.filter(event_type=SecurityAuditEvent.OTP_FAILED).exists()
        )

    @override_settings(CELERY_TASK_ALWAYS_EAGER=False)
    def test_a_broker_that_refuses_the_message_falls_back_to_the_request(self):
        with mock.patch(
            "apps.accounts.tasks.send_otp_sms_task.apply_async",
            side_effect=ConnectionError("broker down"),
        ):
            res = self.client.post(
                reverse("auth-otp-request"),
                {"phone": PHONE, "purpose": "signup"},
                content_type="application/json",
            )

        self.assertEqual(res.status_code, 200)
        self.assertEqual(len(sms.outbox), 1, "the code must still reach the user")


@override_settings(
    EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend",
    AUTH_EMAIL_OTP_ENABLED=True,
    EMAIL_OTP_CODE_LENGTH=6,
)
class QueuedEmailTests(TestCase):
    def _row(self, email="person@example.com"):
        identity, _ = EmailLoginIdentity.objects.get_or_create(email=email)
        return EmailOneTimeCode.objects.create(
            identity=identity,
            code_hash="x",
            expires_at=timezone.now() + timedelta(seconds=300),
        )

    def test_worker_sends_the_code(self):
        row = self._row()

        result = send_otp_email_task.apply(args=[row.pk, "person@example.com", "123456"])

        self.assertTrue(result.get())
        self.assertEqual(len(mail.outbox), 1)
        self.assertIn("123456", mail.outbox[0].body)

    @override_settings(OTP_SEND_MAX_RETRIES=0)
    def test_worker_drops_the_row_when_smtp_keeps_failing(self):
        row = self._row()

        with mock.patch(
            "apps.accounts.email_otp.EmailMultiAlternatives.send",
            side_effect=OSError("smtp down"),
        ):
            result = send_otp_email_task.apply(args=[row.pk, "person@example.com", "123456"])

        self.assertFalse(result.get())
        self.assertFalse(EmailOneTimeCode.objects.filter(pk=row.pk).exists())


@override_settings(SMS_BACKEND="console", OTP_MAX_PER_IP_PER_WINDOW=100)
class LaunchBurstTests(TestCase):
    """A hundred people signing up together, all from one address.

    This is the limit check, not a timing test: it proves the per-address
    caps and the request throttle let the whole burst through. Timing is what
    ``manage.py otp_load_test`` measures.
    """

    def setUp(self):
        caches["throttle"].clear()
        sms.outbox.clear()

    def test_a_hundred_signups_from_one_address_all_get_a_code(self):
        for index in range(100):
            phone = f"0999{index:07d}"
            res = self.client.post(
                reverse("auth-otp-request"),
                {"phone": phone, "purpose": "signup"},
                content_type="application/json",
            )
            self.assertEqual(res.status_code, 200, f"{phone}: {getattr(res, 'data', None)}")

        self.assertEqual(OneTimeCode.objects.count(), 100)
        self.assertEqual(len(sms.outbox), 100)
