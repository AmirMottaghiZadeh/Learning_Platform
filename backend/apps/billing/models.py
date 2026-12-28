"""Plans, one-off products and who may use what.

A Plan (kind "plan": a subscription tier, or "product": something sold on
its own) is a set of Features, each optionally capped per day or month, and
a few prices -- one per duration. Buying one gives the learner an
Entitlement that carries a snapshot of the plan's features at that moment,
so a later edit of the plan only reaches later buyers. The one plan marked
`is_free` is what every learner has without paying, read live.
"""

from django.conf import settings
from django.db import models
from django.db.models import Q
from django.utils import timezone

from .catalog import BUILTIN_KEYS, SCOPE_TYPES, WIRED_CUSTOM_KEYS
from .jalali import fa_digits

PERIOD_DAY = "day"
PERIOD_MONTH = "month"
PERIOD_CHOICES = [(PERIOD_DAY, "در روز"), (PERIOD_MONTH, "در ماه")]


class Feature(models.Model):
    KIND_BUILTIN = "builtin"
    KIND_CONTENT = "content"
    KIND_CUSTOM = "custom"
    KIND_CHOICES = [
        (KIND_BUILTIN, "امکان اصلی اپ"),
        (KIND_CONTENT, "دسترسی به محتوا"),
        (KIND_CUSTOM, "امکان سفارشی"),
    ]

    key = models.SlugField(max_length=60, unique=True)
    name_fa = models.CharField(max_length=120)
    name_en = models.CharField(max_length=120, blank=True)
    description_fa = models.CharField(max_length=255, blank=True)
    kind = models.CharField(max_length=10, choices=KIND_CHOICES, default=KIND_CUSTOM)
    # Countable features can be capped per day or month in a plan; `unit` is
    # what one use is ("مقاله", "کارت").
    countable = models.BooleanField(default=False)
    unit_fa = models.CharField(max_length=30, blank=True)
    # Content features only: which content this one fences off.
    scope_type = models.CharField(max_length=30, choices=SCOPE_TYPES, blank=True)
    scope_value = models.CharField(max_length=60, blank=True)
    is_active = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=100)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["order", "id"]

    def __str__(self):
        return self.name_fa

    @property
    def is_wired(self):
        """False for a custom feature no code checks yet: it can sit in plans
        but opens and locks nothing until a developer connects it."""
        if self.kind == self.KIND_CUSTOM:
            return self.key in WIRED_CUSTOM_KEYS
        return self.kind == self.KIND_CONTENT or self.key in BUILTIN_KEYS


class Plan(models.Model):
    KIND_PLAN = "plan"
    KIND_PRODUCT = "product"
    KIND_CHOICES = [(KIND_PLAN, "پلن اشتراک"), (KIND_PRODUCT, "محصول تکی")]

    STATUS_ACTIVE = "active"
    STATUS_HIDDEN = "hidden"
    STATUS_INACTIVE = "inactive"
    STATUS_CHOICES = [
        (STATUS_ACTIVE, "فعال و قابل خرید"),
        (STATUS_HIDDEN, "مخفی (فقط دستی یا با لینک)"),
        (STATUS_INACTIVE, "غیرفعال"),
    ]

    AUDIENCE_CHOICES = [("all", "همه"), ("pharmacy", "داروسازی"), ("medicine", "پزشکی")]

    kind = models.CharField(max_length=10, choices=KIND_CHOICES, default=KIND_PLAN)
    slug = models.SlugField(max_length=60, unique=True)
    name_fa = models.CharField(max_length=120)
    name_en = models.CharField(max_length=120, blank=True)
    tagline_fa = models.CharField(max_length=160, blank=True)
    # How the plan shows on the plans page and in the catalogue.
    description_fa = models.TextField(max_length=1000, blank=True)
    badge_fa = models.CharField(max_length=30, blank=True)  # "محبوب‌ترین"
    cta_label_fa = models.CharField(max_length=40, blank=True)  # the buy button; empty = the default
    # More selling points under the features, one per line.
    extra_lines_fa = models.TextField(max_length=1500, blank=True)
    audience = models.CharField(max_length=10, choices=AUDIENCE_CHOICES, default="all")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_ACTIVE)
    is_free = models.BooleanField(default=False)
    features = models.ManyToManyField(Feature, through="PlanFeature", related_name="plans")
    order = models.PositiveIntegerField(default=100)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["kind", "order", "id"]
        constraints = [
            models.UniqueConstraint(fields=["is_free"], condition=Q(is_free=True), name="billing_one_free_plan"),
        ]

    def __str__(self):
        return self.name_fa

    @property
    def extra_lines(self):
        return [line.strip() for line in self.extra_lines_fa.splitlines() if line.strip()]

    @property
    def can_be_deleted(self):
        """Only a plan nobody ever bought or was given: orders and access keep
        pointing at their plan."""
        return not self.is_free and not self.orders.exists() and not self.entitlements.exists()


class PlanFeature(models.Model):
    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name="plan_features")
    feature = models.ForeignKey(Feature, on_delete=models.CASCADE, related_name="plan_features")
    # None = unlimited. Only meaningful on a countable feature.
    limit = models.PositiveIntegerField(null=True, blank=True)
    period = models.CharField(max_length=5, choices=PERIOD_CHOICES, default=PERIOD_DAY)
    # How the plans page words this feature for this plan; empty = its name
    # and cap. Unlisted features still apply, they just aren't advertised.
    label_fa = models.CharField(max_length=160, blank=True)
    is_listed = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["plan", "feature"], name="billing_plan_feature_once")]

    def snapshot(self):
        limited = self.feature.countable and self.limit is not None
        return {"limit": self.limit if limited else None, "period": self.period if limited else ""}


class PlanPrice(models.Model):
    plan = models.ForeignKey(Plan, on_delete=models.CASCADE, related_name="prices")
    # None = permanent access (products).
    duration_days = models.PositiveIntegerField(null=True, blank=True)
    price_toman = models.PositiveBigIntegerField()
    # The price before, shown struck through when higher than price_toman.
    compare_at_toman = models.PositiveBigIntegerField(null=True, blank=True)
    label_fa = models.CharField(max_length=40, blank=True)  # "به‌صرفه‌ترین"
    is_active = models.BooleanField(default=True)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ["order", "duration_days", "id"]

    def __str__(self):
        return f"{self.plan} · {self.duration_label}"

    @property
    def duration_label(self):
        days = self.duration_days
        if days is None:
            return "دائمی"
        if days == 365:
            return "۱ ساله"
        if days % 30 == 0:
            return fa_digits(f"{days // 30} ماهه")
        return fa_digits(f"{days} روزه")


class DiscountCode(models.Model):
    KIND_PERCENT, KIND_AMOUNT, KIND_FINAL = "percent", "amount", "final"
    KIND_CHOICES = [
        (KIND_PERCENT, "درصدی"),
        (KIND_FINAL, "رساندن قیمت به مبلغ مشخص"),
        (KIND_AMOUNT, "کم کردن مبلغ ثابت"),
    ]

    code = models.CharField(max_length=40, unique=True)
    # Exactly one of the three is set: a percentage off, an amount off, or
    # the price the buyer pays (a price at or under it has nothing off).
    percent = models.PositiveSmallIntegerField(null=True, blank=True)
    amount_toman = models.PositiveBigIntegerField(null=True, blank=True)
    final_price_toman = models.PositiveBigIntegerField(null=True, blank=True)
    max_uses = models.PositiveIntegerField(null=True, blank=True)
    used_count = models.PositiveIntegerField(default=0)
    starts_at = models.DateTimeField(null=True, blank=True)
    ends_at = models.DateTimeField(null=True, blank=True)
    # Empty = valid on every plan and product.
    plans = models.ManyToManyField(Plan, blank=True, related_name="discount_codes")
    is_active = models.BooleanField(default=True)
    note = models.CharField(max_length=160, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=(Q(percent__isnull=False) & Q(amount_toman__isnull=True) & Q(final_price_toman__isnull=True))
                | (Q(percent__isnull=True) & Q(amount_toman__isnull=False) & Q(final_price_toman__isnull=True))
                | (Q(percent__isnull=True) & Q(amount_toman__isnull=True) & Q(final_price_toman__isnull=False)),
                name="billing_discount_one_kind",
            ),
            models.CheckConstraint(
                condition=Q(percent__isnull=True) | Q(percent__gte=1, percent__lte=100),
                name="billing_discount_percent_range",
            ),
        ]

    def __str__(self):
        return self.code

    @property
    def kind(self):
        if self.percent is not None:
            return self.KIND_PERCENT
        return self.KIND_FINAL if self.final_price_toman is not None else self.KIND_AMOUNT

    @property
    def value(self):
        return {self.KIND_PERCENT: self.percent, self.KIND_AMOUNT: self.amount_toman, self.KIND_FINAL: self.final_price_toman}[self.kind]

    def off_for(self, amount):
        """How much this code takes off a price of `amount` toman."""
        if self.kind == self.KIND_PERCENT:
            return amount * self.percent // 100
        if self.kind == self.KIND_FINAL:
            return max(0, amount - self.final_price_toman)
        return min(self.amount_toman, amount)


class Order(models.Model):
    PURPOSE_ACCESS = "access"
    PURPOSE_SEARCH_CREDIT = "search_credit"
    purpose = models.CharField(max_length=16, default=PURPOSE_ACCESS,
        choices=[(PURPOSE_ACCESS, "اشتراک و محصول"), (PURPOSE_SEARCH_CREDIT, "اعتبار سرچ هوشمند")])
    credit_package = models.ForeignKey("ai_wallet.CreditPackage", null=True, blank=True, on_delete=models.SET_NULL, related_name="purchases")
    credit_amount = models.DecimalField(max_digits=22, decimal_places=6, default=0)
    item_label = models.CharField(max_length=120, blank=True)
    credit_request_id = models.CharField(max_length=128, blank=True)
    credit_request_fingerprint = models.CharField(max_length=64, blank=True)
    gateway_payment_url = models.URLField(max_length=1000, blank=True)
    STATUS_PENDING = "pending"
    STATUS_PAID = "paid"
    STATUS_FAILED = "failed"
    STATUS_CANCELED = "canceled"
    STATUS_CHOICES = [
        (STATUS_PENDING, "در انتظار پرداخت"),
        (STATUS_PAID, "پرداخت‌شده"),
        (STATUS_FAILED, "ناموفق"),
        (STATUS_CANCELED, "لغوشده"),
    ]

    # Where the purchase started: the result page sends the buyer back there.
    CHANNEL_SITE = "site"
    CHANNEL_WEB = "web"
    CHANNEL_ANDROID = "android"
    CHANNEL_CHOICES = [(CHANNEL_SITE, "سایت"), (CHANNEL_WEB, "وب‌اپ"), (CHANNEL_ANDROID, "اپ اندروید")]

    # Null once the buyer's account is deleted: a paid order stays for the
    # sales figures and the books, labelled with who it was.
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="billing_orders"
    )
    deleted_user_label = models.CharField(max_length=160, blank=True)
    plan = models.ForeignKey(Plan, null=True, blank=True, on_delete=models.PROTECT, related_name="orders")
    price = models.ForeignKey(PlanPrice, on_delete=models.SET_NULL, null=True, related_name="orders")
    duration_days = models.PositiveIntegerField(null=True, blank=True)
    amount_toman = models.PositiveBigIntegerField()
    discount = models.ForeignKey(DiscountCode, on_delete=models.SET_NULL, null=True, blank=True, related_name="orders")
    discount_toman = models.PositiveBigIntegerField(default=0)
    payable_toman = models.PositiveBigIntegerField()
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default=STATUS_PENDING)
    gateway = models.CharField(max_length=20, blank=True)
    channel = models.CharField(max_length=10, choices=CHANNEL_CHOICES, default=CHANNEL_SITE)
    authority = models.CharField(max_length=64, null=True, blank=True, unique=True)
    ref_id = models.CharField(max_length=64, blank=True)
    # The gateway's own id for the settled payment when it differs from the
    # tracking code shown to the buyer (SEP's RefNum, which verify and reverse
    # take); one receipt may settle only one order.
    gateway_ref = models.CharField(max_length=64, blank=True, db_index=True)
    card_pan = models.CharField(max_length=32, blank=True)
    error = models.CharField(max_length=255, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    paid_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.CheckConstraint(condition=(Q(purpose="access", plan__isnull=False, credit_amount=0)
            | Q(purpose="search_credit", plan__isnull=True, credit_amount__gt=0)), name="billing_order_valid_purpose"),
            models.UniqueConstraint(fields=["user", "credit_request_id"],
                condition=Q(purpose="search_credit") & ~Q(credit_request_id=""), name="billing_credit_checkout_once")]
        indexes = [
            models.Index(fields=["status", "-paid_at"], name="billing_order_paid_idx"),
            models.Index(fields=["user", "-created_at"], name="billing_order_user_idx"),
        ]

    def __str__(self):
        return f"Order<{self.pk}>"

    @property
    def is_search_credit(self):
        return self.purpose == self.PURPOSE_SEARCH_CREDIT

    @property
    def item_name(self):
        return self.item_label if self.is_search_credit else self.plan.name_fa


class Entitlement(models.Model):
    SOURCE_PURCHASE = "purchase"
    SOURCE_ADMIN = "admin"
    SOURCE_TRIAL = "trial"
    SOURCE_CHOICES = [
        (SOURCE_PURCHASE, "خرید"),
        (SOURCE_ADMIN, "داده‌شده توسط ادمین"),
        (SOURCE_TRIAL, "هدیهٔ ثبت‌نام"),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="entitlements")
    plan = models.ForeignKey(Plan, on_delete=models.PROTECT, related_name="entitlements")
    source = models.CharField(max_length=10, choices=SOURCE_CHOICES)
    order = models.OneToOneField(Order, on_delete=models.SET_NULL, null=True, blank=True, related_name="entitlement")
    starts_at = models.DateTimeField(default=timezone.now)
    # None = permanent.
    ends_at = models.DateTimeField(null=True, blank=True)
    # {feature_key: {"limit": int | None, "period": "day" | "month" | ""}}
    # as the plan stood when this was bought or granted.
    features = models.JSONField(default=dict)
    granted_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    note = models.CharField(max_length=255, blank=True)
    revoked_at = models.DateTimeField(null=True, blank=True)
    revoked_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-starts_at", "-id"]
        indexes = [models.Index(fields=["user", "revoked_at", "ends_at"], name="billing_ent_user_idx")]

    def __str__(self):
        return f"{self.user_id} · {self.plan}"

    def is_active_at(self, when):
        return (
            self.revoked_at is None
            and self.starts_at <= when
            and (self.ends_at is None or self.ends_at > when)
        )


class UsageRecord(models.Model):
    """One counted use of a capped feature: the item used (an article, a
    question) once per period, so opening the same article twice in a day
    counts once."""

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="+")
    feature_key = models.CharField(max_length=60)
    period = models.CharField(max_length=5, choices=PERIOD_CHOICES)
    period_start = models.DateField()
    item_key = models.CharField(max_length=200)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["user", "feature_key", "period", "period_start", "item_key"],
                name="billing_usage_once",
            ),
        ]
        indexes = [
            models.Index(fields=["user", "feature_key", "period", "period_start"], name="billing_usage_idx"),
        ]


class AdminAction(models.Model):
    """Everything an operator does in the console, for the audit log."""

    actor = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, related_name="+")
    target_user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    action = models.CharField(max_length=40)
    summary = models.CharField(max_length=255)
    details = models.JSONField(default=dict, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]
        indexes = [models.Index(fields=["target_user", "-created_at"], name="billing_action_user_idx")]


class PaymentGateway(models.Model):
    """A payment gateway the console has set up: at most one per kind. The
    enabled ones are offered in priority order (lowest first); with none set
    up at all, the environment's BILLING_GATEWAY and matching gateway settings
    apply."""

    KIND_ZARINPAL, KIND_SEP, KIND_ZIBAL = "zarinpal", "sep", "zibal"
    KIND_CHOICES = [
        (KIND_ZARINPAL, "زرین‌پال"),
        (KIND_SEP, "سامان (سپ)"),
        (KIND_ZIBAL, "زیبال"),
    ]

    kind = models.CharField(max_length=20, choices=KIND_CHOICES, unique=True)
    title = models.CharField(max_length=60, blank=True)
    is_enabled = models.BooleanField(default=True)
    priority = models.PositiveSmallIntegerField(default=10)
    # The gateway's merchant id or terminal number, depending on its kind.
    merchant_id = models.CharField(max_length=64, blank=True)
    sandbox = models.BooleanField(default=False)
    last_test_at = models.DateTimeField(null=True, blank=True)
    last_test_ok = models.BooleanField(null=True, blank=True)
    last_test_message = models.CharField(max_length=255, blank=True)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["priority", "id"]

    def __str__(self):
        return self.display_name

    @property
    def display_name(self):
        return self.title or self.get_kind_display()


class BillingSettings(models.Model):
    """The console's switches: one row. An empty field (or no row) falls
    back to the environment variable of the same meaning, so the console
    only overrides what an operator has actually set. The gateways
    themselves are PaymentGateway rows."""

    return_url = models.URLField(blank=True)
    enforcement_enabled = models.BooleanField(null=True, blank=True)
    sales_enabled = models.BooleanField(default=True)
    # Anyone opening the app gets a throwaway guest account, no sign-in --
    # for showing the content to a reviewer (sms.ir's site check).
    guest_access_enabled = models.BooleanField(default=False)
    # Every newly created account gets this plan for this many days (the
    # owner's terms, 2026-12-29: 3 days of Pro). No plan: no gift.
    signup_gift_plan = models.ForeignKey(Plan, on_delete=models.SET_NULL, null=True, blank=True, related_name="+")
    signup_gift_days = models.PositiveSmallIntegerField(default=3)
    updated_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.SET_NULL, null=True, blank=True, related_name="+"
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name_plural = "billing settings"


class GuestAccount(models.Model):
    """Marks a throwaway account made for a visitor while guest access is on."""

    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="guest_account")
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
