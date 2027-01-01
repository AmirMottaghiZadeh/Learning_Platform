"""Customer club membership sync and sms.ir promotional SMS delivery."""

import json
import logging
import urllib.error
import urllib.request
from datetime import datetime
from decimal import Decimal, InvalidOperation

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.accounts.models import LearnerProfile
from apps.accounts.phone import InvalidPhone, normalize_phone

from .models import (
    CustomerClubCampaign,
    CustomerClubDelivery,
    CustomerClubMember,
    CustomerClubSettings,
)

logger = logging.getLogger(__name__)

# sms.ir bulk endpoint accepts at most 100 recipients in one request.
BATCH_SIZE = 100

SMSIR_STATUS_MESSAGES = {
    10: "کلید وب‌سرویس نامعتبر است.",
    11: "کلید وب‌سرویس غیرفعال است.",
    12: "کلید وب‌سرویس برای IP تعریف‌شده محدود شده است.",
    13: "حساب SMS.ir غیرفعال است.",
    14: "حساب SMS.ir معلق شده است.",
    20: "محدودیت تعداد درخواست SMS.ir.",
    101: "شماره خط ارسال نامعتبر است.",
    102: "اعتبار پنل پیامکی کافی نیست.",
    103: "متن پیامک خالی است یا مجاز نیست.",
    104: "شماره موبایل نامعتبر است.",
    105: "تعداد شماره‌ها از ۱۰۰ در یک درخواست بیشتر است.",
    107: "فهرست شماره‌ها خالی است.",
    109: "زمان ارسال نامعتبر است.",
    117: "متن پیامک مورد تأیید نیست.",
    123: "خط ارسال نیاز به فعال‌سازی دارد.",
}


class CustomerClubError(Exception):
    """A rule or provider failure the admin should see in the panel."""


class SmsIrError(CustomerClubError):
    """sms.ir refused the request or was unreachable."""


def current_settings():
    """The singleton settings row (created on first use)."""
    config, _ = CustomerClubSettings.objects.get_or_create(pk=1)
    return config


def configuration_problem(config=None):
    """Why the club cannot send SMS right now, or "" when it can."""
    config = config or current_settings()
    if not config.enabled:
        return "باشگاه مشتریان هنوز فعال نشده است."
    if not config.effective_api_key:
        return "کلید API پنل پیامکی (SMS.ir) تنظیم نشده است."
    if not config.effective_line_number:
        return "شماره خط ارسال پیامک تنظیم نشده است."
    return ""


def _member_name(profile):
    """First and last name for a member, from the user or the profile display name."""
    user = profile.user
    first = (user.first_name or "").strip()
    last = (user.last_name or "").strip()
    if not (first or last):
        display = (profile.display_name or "").strip()
        if display:
            parts = display.split(None, 1)
            first = parts[0]
            last = parts[1] if len(parts) > 1 else ""
    return first[:150], last[:150]


def sync_profile(profile):
    """Create/update the club membership of one verified-phone profile.

    A phone is stored on LearnerProfile only after SMS verification during
    sign-up, so it is the membership criterion. Profiles without a phone are
    never enrolled. Name changes are propagated on profile/user saves.
    """
    if profile is None:
        return None
    phone = (profile.phone or "").strip()
    if not phone:
        return None
    try:
        phone = normalize_phone(phone)
    except InvalidPhone:
        logger.warning("customer_club_invalid_phone profile_id=%s", profile.pk)
        return None
    first, last = _member_name(profile)
    joined = profile.phone_verified_at or profile.created_at or timezone.now()
    member = CustomerClubMember.objects.filter(profile=profile).first()
    if member is None:
        try:
            member, _ = CustomerClubMember.objects.get_or_create(
                profile=profile,
                defaults={
                    "phone": phone,
                    "first_name": first,
                    "last_name": last,
                    "joined_at": joined,
                },
            )
        except IntegrityError:
            # The same phone was enrolled through a parallel request.
            member = CustomerClubMember.objects.filter(phone=phone).first()
        return member
    changed = []
    for field, value in (("phone", phone), ("first_name", first), ("last_name", last)):
        if getattr(member, field) != value:
            setattr(member, field, value)
            changed.append(field)
    if changed:
        try:
            member.save(update_fields=[*changed, "updated_at"])
        except IntegrityError:
            logger.warning("customer_club_member_phone_conflict member_id=%s", member.pk)
    return member


def sync_members():
    """Backfill/refresh memberships for every phone-verified learner.

    New sign-ups are enrolled immediately by signals; this layered pass covers
    accounts created before the club existed and refreshes names in bulk.
    """
    profiles = list(
        LearnerProfile.objects.select_related("user")
        .exclude(phone__isnull=True)
        .exclude(phone="")
    )
    existing = {member.profile_id: member for member in CustomerClubMember.objects.all()}
    phones = {member.phone: member for member in existing.values()}
    to_create, to_update = [], []
    for profile in profiles:
        try:
            phone = normalize_phone(profile.phone)
        except InvalidPhone:
            continue
        first, last = _member_name(profile)
        member = existing.get(profile.pk)
        if member is None:
            if phone in phones and phones[phone].profile_id != profile.pk:
                continue
            created = CustomerClubMember(
                profile=profile,
                phone=phone,
                first_name=first,
                last_name=last,
                joined_at=profile.phone_verified_at or profile.created_at or timezone.now(),
            )
            to_create.append(created)
            phones[phone] = created
            continue
        changed = False
        for field, value in (("phone", phone), ("first_name", first), ("last_name", last)):
            if getattr(member, field) != value:
                setattr(member, field, value)
                changed = True
        if changed:
            member.updated_at = timezone.now()
            to_update.append(member)
    if to_create:
        try:
            CustomerClubMember.objects.bulk_create(to_create, ignore_conflicts=True)
        except IntegrityError:
            logger.warning("customer_club_bulk_create_conflict")
    if to_update:
        try:
            CustomerClubMember.objects.bulk_update(
                to_update, ["phone", "first_name", "last_name", "updated_at"]
            )
        except IntegrityError:
            # A duplicate phone in the bulk update: keep the rest working by
            # updating one by one, skipping conflicting rows.
            for member in to_update:
                try:
                    member.save(update_fields=["phone", "first_name", "last_name", "updated_at"])
                except IntegrityError:
                    logger.warning("customer_club_member_sync_conflict member_id=%s", member.pk)
    return len(to_create) + len(to_update)


def sync_if_needed():
    """Run the backfill only when a phone-verified profile has no membership yet."""
    missing = (
        LearnerProfile.objects.exclude(phone__isnull=True)
        .exclude(phone="")
        .filter(club_membership__isnull=True)
        .exists()
    )
    if missing:
        return sync_members()
    return 0


def active_members():
    return CustomerClubMember.objects.filter(
        is_active=True,
        profile__user__is_active=True,
    ).select_related("profile__user")


def recipients(member_ids=None):
    """Active members to receive a campaign, optionally limited to ids."""
    qs = active_members().order_by("id")
    if member_ids is not None:
        qs = qs.filter(pk__in=member_ids)
    seen, result = set(), []
    for member in qs:
        if member.phone in seen:
            continue
        seen.add(member.phone)
        result.append(member)
    return result


def _request_json(url, *, method="POST", payload=None, api_key="", timeout=None):
    if not api_key:
        raise SmsIrError("کلید API پنل پیامکی تنظیم نشده است.")
    headers = {
        "X-API-KEY": api_key,
        "Content-Type": "application/json",
        "Accept": "application/json",
    }
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=timeout or settings.SMSIR_TIMEOUT_SECONDS) as response:
            raw = response.read() or b"{}"
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            body = json.loads(exc.read() or b"{}")
            detail = str(body.get("message", "") or "")
            code = body.get("status")
            if code in SMSIR_STATUS_MESSAGES:
                detail = f"{SMSIR_STATUS_MESSAGES[code]} {detail}".strip()
        except (ValueError, AttributeError):
            pass
        logger.error("sms.ir HTTP %s: %s", exc.code, detail)
        raise SmsIrError(f"SMS.ir HTTP {exc.code}: {detail}".strip(": ")) from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        logger.error("sms.ir unreachable: %s", exc)
        raise SmsIrError(f"ارتباط با SMS.ir برقرار نشد: {exc}") from exc
    try:
        payload_data = json.loads(raw.decode("utf-8") if isinstance(raw, bytes) else raw)
    except (ValueError, UnicodeDecodeError) as exc:
        raise SmsIrError("پاسخ SMS.ir قابل خواندن نبود.") from exc
    if not isinstance(payload_data, dict):
        raise SmsIrError("پاسخ SMS.ir نامعتبر است.")
    if payload_data.get("status") != 1:
        code = payload_data.get("status")
        message = payload_data.get("message") or SMSIR_STATUS_MESSAGES.get(code) or "خطای ناشناخته"
        if code in SMSIR_STATUS_MESSAGES:
            message = f"{SMSIR_STATUS_MESSAGES[code]} ({message})"
        logger.error("sms.ir status %s: %s", code, message)
        raise SmsIrError(f"SMS.ir: {message}")
    return payload_data.get("data")


def send_bulk(*, api_key, line_number, message_text, mobiles, send_datetime=None):
    """Send one text to up to 100 recipients through /v1/send/bulk."""
    mobiles = [str(mobile) for mobile in mobiles if mobile]
    if not mobiles:
        raise SmsIrError("هیچ شماره‌ای برای ارسال وجود ندارد.")
    if len(mobiles) > BATCH_SIZE:
        raise SmsIrError(f"حداکثر {BATCH_SIZE} شماره در هر درخواست SMS.ir مجاز است.")
    if not (message_text or "").strip():
        raise SmsIrError("متن پیامک خالی است.")
    payload = {
        "lineNumber": int(line_number),
        "messageText": message_text,
        "mobiles": mobiles,
    }
    if send_datetime is not None:
        payload["sendDateTime"] = int(send_datetime.timestamp())
    data = _request_json(
        getattr(settings, "SMSIR_BULK_URL", "https://api.sms.ir/v1/send/bulk"),
        payload=payload,
        api_key=api_key,
        timeout=getattr(settings, "SMSIR_TIMEOUT_SECONDS", 10),
    )
    return data if isinstance(data, dict) else {}


def check_credit(config=None):
    config = config or current_settings()
    api_key = config.effective_api_key
    if not api_key:
        raise SmsIrError("کلید API پنل پیامکی تنظیم نشده است.")
    data = _request_json(
        getattr(settings, "SMSIR_CREDIT_URL", "https://api.sms.ir/v1/credit"),
        method="GET",
        api_key=api_key,
        timeout=getattr(settings, "SMSIR_TIMEOUT_SECONDS", 10),
    )
    return data


def create_and_send_campaign(*, message_text, title="", created_by=None, member_ids=None,
                             scheduled_at=None, config=None):
    """Create a campaign and deliver it in bounded batches.

    Returns the saved campaign. Raises CustomerClubError when the club is not
    configured or there are no eligible recipients.
    """
    config = config or current_settings()
    problem = configuration_problem(config)
    if problem:
        raise CustomerClubError(problem)
    message_text = (message_text or "").strip()
    if not message_text:
        raise CustomerClubError("متن پیامک را بنویسید.")
    sync_members()
    people = recipients(member_ids)
    if not people:
        raise CustomerClubError("هیچ عضو فعالی برای دریافت پیامک انتخاب نشده است.")
    line_number = config.effective_line_number
    now = timezone.now()
    with transaction.atomic():
        campaign = CustomerClubCampaign.objects.create(
            title=(title or "").strip()[:120],
            message_text=message_text,
            line_number=line_number,
            scheduled_at=scheduled_at,
            total_count=len(people),
            created_by=created_by,
            status=CustomerClubCampaign.STATUS_SCHEDULED if scheduled_at else CustomerClubCampaign.STATUS_SENDING,
        )
        CustomerClubDelivery.objects.bulk_create([
            CustomerClubDelivery(
                campaign=campaign,
                member=member,
                phone=member.phone,
                first_name=member.first_name,
                last_name=member.last_name,
            )
            for member in people
        ])
    deliver_campaign(campaign, config=config)
    return campaign


def deliver_campaign(campaign, config=None):
    """Send all pending deliveries of a campaign and record provider results."""
    config = config or current_settings()
    api_key = config.effective_api_key
    pending = list(campaign.deliveries.filter(status=CustomerClubDelivery.STATUS_PENDING).order_by("id"))
    sent_now = 0
    packs = list(campaign.provider_pack_ids or [])
    total_cost = Decimal(str(campaign.cost or 0))
    for start in range(0, len(pending), BATCH_SIZE):
        chunk = pending[start:start + BATCH_SIZE]
        try:
            data = send_bulk(
                api_key=api_key,
                line_number=campaign.line_number,
                message_text=campaign.message_text,
                mobiles=[delivery.phone for delivery in chunk],
                send_datetime=campaign.scheduled_at,
            )
        except SmsIrError as exc:
            message = str(exc)[:255]
            failed = list(campaign.deliveries.filter(status=CustomerClubDelivery.STATUS_PENDING))
            for delivery in failed:
                delivery.status = CustomerClubDelivery.STATUS_FAILED
                delivery.error = message
                delivery.updated_at = timezone.now()
            CustomerClubDelivery.objects.bulk_update(failed, ["status", "error", "updated_at"])
            campaign.error = message
            break
        message_ids = data.get("messageIds") if isinstance(data.get("messageIds"), list) else []
        if data.get("packId"):
            packs.append(str(data["packId"]))
        try:
            batch_cost = Decimal(str(data.get("cost") or 0))
        except (InvalidOperation, ValueError):
            batch_cost = Decimal("0")
        total_cost += batch_cost
        now = timezone.now()
        for index, delivery in enumerate(chunk):
            message_id = message_ids[index] if index < len(message_ids) else None
            delivery.provider_message_id = "" if message_id is None else str(message_id)
            if message_id is None:
                delivery.status = CustomerClubDelivery.STATUS_INVALID
                delivery.error = "شماره نامعتبر است یا متن طولانی‌تر از حد مجاز است."
            elif str(message_id) == "0":
                delivery.status = CustomerClubDelivery.STATUS_BLACKLISTED
                delivery.error = "شماره در لیست سیاه پیامک است."
            else:
                delivery.status = (CustomerClubDelivery.STATUS_SCHEDULED if campaign.scheduled_at
                                   else CustomerClubDelivery.STATUS_SENT)
                delivery.sent_at = now
                sent_now += 1
                delivery.error = ""
            delivery.cost = batch_cost / len(chunk) if chunk and batch_cost else None
            delivery.updated_at = now
        CustomerClubDelivery.objects.bulk_update(
            chunk, ["status", "provider_message_id", "error", "sent_at", "cost", "updated_at"]
        )
        sent_ids = [delivery.member_id for delivery in chunk
                    if delivery.member_id and delivery.status in {
                        CustomerClubDelivery.STATUS_SENT, CustomerClubDelivery.STATUS_SCHEDULED}]
        if sent_ids:
            CustomerClubMember.objects.filter(pk__in=sent_ids).update(last_sms_at=now)
    sent_count = campaign.deliveries.filter(
        status__in=[CustomerClubDelivery.STATUS_SENT, CustomerClubDelivery.STATUS_SCHEDULED]
    ).count()
    failed_count = campaign.total_count - sent_count
    if sent_count == 0 and failed_count > 0:
        campaign.status = CustomerClubCampaign.STATUS_FAILED
    elif failed_count == 0:
        campaign.status = (CustomerClubCampaign.STATUS_SCHEDULED if campaign.scheduled_at
                           else CustomerClubCampaign.STATUS_SENT)
    else:
        campaign.status = CustomerClubCampaign.STATUS_PARTIAL
    campaign.sent_count = sent_count
    campaign.failed_count = failed_count
    campaign.cost = total_cost
    campaign.provider_pack_ids = packs
    campaign.finished_at = timezone.now()
    campaign.save(update_fields=[
        "status", "sent_count", "failed_count", "cost", "provider_pack_ids",
        "error", "finished_at", "updated_at",
    ])
    return campaign


def schedule_datetime_to_unix(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        return int(value.timestamp())
    return int(value)
