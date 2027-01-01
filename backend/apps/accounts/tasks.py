"""Account background work.

SMTP is a third-party dependency with unbounded latency. Keeping it in the
request meant a slow mail host stalled a web worker and a transient failure was
lost, so delivery moved behind the queue with a bounded retry budget.

SMS codes follow the same rule: a provider round trip inside the sign-up
request held an execution slot for up to SMSIR_TIMEOUT_SECONDS, so a hundred
people arriving together queued behind each other instead of behind the
provider. The code is created in the request and delivered from the queue.
"""

import logging

from celery import shared_task
from django.conf import settings
from django.contrib.auth import get_user_model

from apps.core.celery_tasks import PlatformTask

from .models import EmailOneTimeCode, OneTimeCode, SecurityAuditEvent
from .services import record_security_event
from .sms import SmsSendError, mask, send_code

logger = logging.getLogger(__name__)


class OtpDeliveryTask(PlatformTask):
    """A code is short-lived, so retries are seconds, not the platform's
    minutes-long default.

    The code stays valid for OTP_TTL_SECONDS (120) and the next one may be
    asked for after OTP_RESEND_SECONDS (60). Retrying past that would deliver
    a code the user has already replaced, so the budget ends well inside the
    window and the row is dropped so the resend gap does not hold them.
    """

    def retry_with_backoff(self, exc):
        retries = self.request.retries if self.request else 0
        raise self.retry(
            exc=exc,
            countdown=min(8, 2 ** max(0, retries)),
            max_retries=settings.OTP_SEND_MAX_RETRIES,
        )

    def give_up(self, row, channel, exc):
        """Drop a code that never left, and leave a trace for the operator."""
        code_id = row.pk
        logger.error(
            "OTP %s code id=%s not delivered after %s attempts: %s",
            channel,
            code_id,
            settings.OTP_SEND_MAX_RETRIES,
            exc,
        )
        row.delete()
        record_security_event(
            SecurityAuditEvent.OTP_FAILED,
            metadata={"channel": channel, "reason": "delivery_failed", "code_id": code_id},
        )


@shared_task(base=OtpDeliveryTask, bind=True, name="accounts.send_otp_sms")
def send_otp_sms_task(self, code_id, phone, code):
    """Send one SMS code, retrying transient provider failures."""
    from .otp import user_for_phone

    row = OneTimeCode.objects.filter(pk=code_id).first()
    if row is None or row.consumed_at is not None:
        # A newer code replaced it, or it was already handled: sending the
        # old one would only confuse the user.
        return False
    try:
        message_id = send_code(phone, code)
    except SmsSendError as exc:
        if (self.request.retries if self.request else 0) < settings.OTP_SEND_MAX_RETRIES:
            self.retry_with_backoff(exc)
        self.give_up(row, "sms", exc)
        return False
    if message_id:
        OneTimeCode.objects.filter(pk=code_id).update(provider_message_id=message_id[:64])
    record_security_event(
        SecurityAuditEvent.OTP_SENT,
        user=user_for_phone(phone),
        metadata={
            "phone": mask(phone),
            "purpose": row.purpose,
            "channel": "sms",
            "ip_address": row.ip_address,
        },
    )
    return True


@shared_task(base=OtpDeliveryTask, bind=True, name="accounts.send_otp_email")
def send_otp_email_task(self, code_id, email, code):
    """Send one email code, retrying transient SMTP failures."""
    row = EmailOneTimeCode.objects.filter(pk=code_id).first()
    if row is None or row.consumed_at is not None:
        return False
    from .email_otp import build_message

    try:
        if build_message(email, code).send(fail_silently=False) != 1:
            raise ValueError("SMTP accepted no message")
    except Exception as exc:
        if (self.request.retries if self.request else 0) < settings.OTP_SEND_MAX_RETRIES:
            self.retry_with_backoff(exc)
        self.give_up(row, "email", exc)
        return False
    record_security_event(
        SecurityAuditEvent.OTP_SENT,
        metadata={"channel": "email", "ip_address": row.ip_address},
    )
    return True


@shared_task(base=PlatformTask, bind=True, name="accounts.send_password_reset_email")
def send_password_reset_email_task(self, user_id):
    """Deliver one password-reset email, retrying transient SMTP failures."""
    from .services import send_password_reset_email

    user = (
        get_user_model()
        .objects.filter(pk=user_id, is_active=True)
        .first()
    )
    if user is None:
        logger.info("Skipping password-reset email for missing user_id=%s", user_id)
        return False
    if not user.has_usable_password():
        return False

    try:
        send_password_reset_email(user)
    except Exception as exc:
        self.retry_with_backoff(exc)
    return True
