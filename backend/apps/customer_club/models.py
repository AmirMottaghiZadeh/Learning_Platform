"""Customer club membership and promotional SMS campaigns.

Members are the app accounts that proved a mobile number during phone
sign-up (`LearnerProfile.phone`). The admin panel at /manage/app/customer-club/
lists them with their first and last name, and sends promotional SMS through
the sms.ir bulk API. Every recipient and the provider message id is kept for
traceability; no promotional SMS is sent unless the club is explicitly enabled
with an API key and sending line.
"""

from decimal import Decimal

from django.conf import settings
from django.db import models
from django.utils import timezone


class CustomerClubSettings(models.Model):
    """Singleton settings: enable the club and configure the sms.ir panel API."""

    enabled = models.BooleanField(default=False)
    # Empty means fall back to SMSIR_API_KEY from the environment.
    api_key = models.CharField(max_length=500, blank=True)
    # Empty/zero means fall back to SMSIR_LINE_NUMBER from the environment.
    line_number = models.BigIntegerField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "تنظیمات باشگاه مشتریان"
        verbose_name_plural = "تنظیمات باشگاه مشتریان"

    def __str__(self):
        return "CustomerClubSettings"

    @property
    def effective_api_key(self):
        stored = (self.api_key or "").strip()
        return stored or getattr(settings, "SMSIR_API_KEY", "")

    @property
    def effective_line_number(self):
        if self.line_number:
            return int(self.line_number)
        env_line = str(getattr(settings, "SMSIR_LINE_NUMBER", "") or "").strip()
        return int(env_line) if env_line.isdigit() else None

    @property
    def configured(self):
        return bool(self.enabled and self.effective_api_key and self.effective_line_number)


class CustomerClubMember(models.Model):
    """One verified-phone learner in the customer club."""

    profile = models.OneToOneField(
        "accounts.LearnerProfile",
        on_delete=models.CASCADE,
        related_name="club_membership",
    )
    phone = models.CharField(max_length=11, unique=True)
    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    # Admin-controlled: inactive members stay in the list but receive no SMS.
    is_active = models.BooleanField(default=True)
    joined_at = models.DateTimeField(default=timezone.now)
    last_sms_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-joined_at", "-id"]
        indexes = [
            models.Index(fields=["is_active", "-joined_at"], name="club_member_active_idx"),
            models.Index(fields=["phone"], name="club_member_phone_idx"),
        ]

    def __str__(self):
        return f"{self.full_name or self.phone} ({self.phone})"

    @property
    def user(self):
        return self.profile.user

    @property
    def full_name(self):
        name = " ".join(part for part in (self.first_name.strip(), self.last_name.strip()) if part)
        if name:
            return name
        profile = getattr(self, "profile", None)
        if profile is not None and profile.display_name:
            return profile.display_name.strip()
        user = getattr(profile, "user", None)
        if user is not None:
            return (user.get_full_name() or "").strip() or user.get_username()
        return ""

    @property
    def has_name(self):
        return bool((self.first_name or "").strip() or (self.last_name or "").strip())


class CustomerClubCampaign(models.Model):
    STATUS_SENDING = "sending"
    STATUS_SENT = "sent"
    STATUS_SCHEDULED = "scheduled"
    STATUS_PARTIAL = "partial"
    STATUS_FAILED = "failed"
    STATUS_CHOICES = [
        (STATUS_SENDING, "در حال ارسال"),
        (STATUS_SENT, "ارسال شد"),
        (STATUS_SCHEDULED, "زمان‌بندی شد"),
        (STATUS_PARTIAL, "ارسال ناقص"),
        (STATUS_FAILED, "ناموفق"),
    ]

    title = models.CharField(max_length=120, blank=True)
    message_text = models.TextField()
    line_number = models.BigIntegerField()
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_SENDING)
    scheduled_at = models.DateTimeField(null=True, blank=True)
    total_count = models.PositiveIntegerField(default=0)
    sent_count = models.PositiveIntegerField(default=0)
    failed_count = models.PositiveIntegerField(default=0)
    cost = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0"))
    provider_pack_ids = models.JSONField(default=list, blank=True)
    error = models.TextField(blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        null=True,
        blank=True,
        on_delete=models.SET_NULL,
        related_name="+",
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    finished_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return self.title or self.message_text[:40]


class CustomerClubDelivery(models.Model):
    STATUS_PENDING = "pending"
    STATUS_SENT = "sent"
    STATUS_SCHEDULED = "scheduled"
    STATUS_FAILED = "failed"
    STATUS_BLACKLISTED = "blacklisted"
    STATUS_INVALID = "invalid"
    STATUS_CHOICES = [
        (STATUS_PENDING, "در انتظار ارسال"),
        (STATUS_SENT, "ارسال شد"),
        (STATUS_SCHEDULED, "زمان‌بندی شد"),
        (STATUS_FAILED, "ناموفق"),
        (STATUS_BLACKLISTED, "در لیست سیاه"),
        (STATUS_INVALID, "شماره/متن نامعتبر"),
    ]

    campaign = models.ForeignKey(CustomerClubCampaign, on_delete=models.CASCADE, related_name="deliveries")
    member = models.ForeignKey(CustomerClubMember, null=True, blank=True, on_delete=models.SET_NULL, related_name="deliveries")
    phone = models.CharField(max_length=11)
    first_name = models.CharField(max_length=150, blank=True)
    last_name = models.CharField(max_length=150, blank=True)
    status = models.CharField(max_length=16, choices=STATUS_CHOICES, default=STATUS_PENDING)
    provider_message_id = models.CharField(max_length=64, blank=True)
    cost = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    error = models.CharField(max_length=255, blank=True)
    sent_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["id"]
        constraints = [models.UniqueConstraint(fields=["campaign", "phone"], name="club_delivery_phone_once")]
        indexes = [
            models.Index(fields=["campaign", "status"], name="club_delivery_status_idx"),
        ]

    def __str__(self):
        return f"{self.phone} ({self.status})"

    @property
    def full_name(self):
        return " ".join(part for part in (self.first_name.strip(), self.last_name.strip()) if part)
