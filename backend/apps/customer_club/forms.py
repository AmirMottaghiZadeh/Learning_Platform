from datetime import timedelta

from django import forms
from django.conf import settings
from django.utils import timezone
from apps.website.panel.ui import JalaliDateTimeField

from .models import CustomerClubSettings

_DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


class CustomerClubSettingsForm(forms.ModelForm):
    """Enable the club and provide the sms.ir panel key and sending line."""

    api_key = forms.CharField(
        label="کلید API پنل پیامکی (SMS.ir)",
        required=False,
        widget=forms.PasswordInput(
            render_value=False,
            attrs={"dir": "ltr", "autocomplete": "off", "placeholder": "کلید پنل SMS.ir"},
        ),
        help_text="خالی بگذارید تا از متغیر محیطی SMSIR_API_KEY استفاده شود. "
                  "اگر کلیدی ذخیره شده باشد، خالی‌گذاشتن آن را تغییر نمی‌دهد.",
    )
    line_number = forms.CharField(
        label="شماره خط ارسال",
        required=False,
        widget=forms.TextInput(
            attrs={"dir": "ltr", "inputmode": "numeric", "autocomplete": "off",
                   "placeholder": "مثلاً 30004505000017"},
        ),
        help_text="شماره خط ارسال از پنل SMS.ir؛ خالی = متغیر محیطی SMSIR_LINE_NUMBER.",
    )

    class Meta:
        model = CustomerClubSettings
        fields = ["enabled", "api_key", "line_number"]
        labels = {"enabled": "فعال‌سازی باشگاه مشتریان"}
        help_texts = {"enabled": "تا وقتی فعال نشود، هیچ پیامک تبلیغاتی ارسال نمی‌شود."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        instance = getattr(self, "instance", None)
        if instance and instance.pk:
            if instance.line_number:
                self.fields["line_number"].initial = str(instance.line_number)
            if instance.api_key:
                self.fields["api_key"].widget.attrs["placeholder"] = "ذخیره شده؛ برای تغییر کلید تازه را وارد کنید"
            else:
                env_key = getattr(settings, "SMSIR_API_KEY", "")
                if env_key:
                    self.fields["api_key"].widget.attrs["placeholder"] = "از SMSIR_API_KEY محیطی استفاده می‌شود"
        self.fields["enabled"].widget.attrs["class"] = "cl-check"

    def clean_api_key(self):
        value = (self.cleaned_data.get("api_key") or "").strip()
        if not value and self.instance and self.instance.pk:
            return self.instance.api_key
        return value

    def clean_line_number(self):
        raw = (self.cleaned_data.get("line_number") or "").strip().translate(_DIGITS)
        raw = raw.replace(" ", "").replace("-", "")
        if not raw:
            # Blank keeps the stored line; it never wipes an existing setting.
            return self.instance.line_number if self.instance and self.instance.pk else None
        if not raw.isdigit() or not 6 <= len(raw) <= 20:
            raise forms.ValidationError("شماره خط ارسال باید فقط رقم باشد؛ مثلاً 30004505000017.")
        value = int(raw)
        if value <= 0:
            raise forms.ValidationError("شماره خط ارسال معتبر نیست.")
        return value

    def clean(self):
        data = super().clean()
        if not data.get("enabled"):
            return data
        stored_key = (self.instance.api_key if self.instance and self.instance.pk else "") or ""
        effective_key = (data.get("api_key") or stored_key or getattr(settings, "SMSIR_API_KEY", "") or "").strip()
        stored_line = self.instance.line_number if self.instance and self.instance.pk else None
        env_line = str(getattr(settings, "SMSIR_LINE_NUMBER", "") or "").strip()
        effective_line = data.get("line_number") or stored_line or (int(env_line) if env_line.isdigit() else None)
        if not effective_key:
            self.add_error("api_key", "برای فعال‌سازی، کلید API پنل SMS.ir را وارد کنید یا SMSIR_API_KEY را در محیط تنظیم کنید.")
        if not effective_line:
            self.add_error("line_number", "برای فعال‌سازی، شماره خط ارسال را وارد کنید یا SMSIR_LINE_NUMBER را در محیط تنظیم کنید.")
        return data


class CampaignForm(forms.Form):
    AUDIENCE_ALL = "all"
    AUDIENCE_SELECTED = "selected"
    AUDIENCE_CHOICES = [
        (AUDIENCE_ALL, "همهٔ اعضای فعال باشگاه"),
        (AUDIENCE_SELECTED, "فقط اعضای انتخاب‌شده از جدول زیر"),
    ]

    title = forms.CharField(
        label="عنوان داخلی (اختیاری)",
        required=False,
        max_length=120,
        widget=forms.TextInput(attrs={"maxlength": 120, "placeholder": "مثلاً تخفیف ویژهٔ آبان"}),
    )
    message_text = forms.CharField(
        label="متن پیامک",
        max_length=1000,
        widget=forms.Textarea(attrs={"rows": 5, "maxlength": 1000, "placeholder": "متن پیامک تبلیغاتی را اینجا بنویسید…"}),
    )
    audience = forms.ChoiceField(label="گیرندگان", choices=AUDIENCE_CHOICES, initial=AUDIENCE_ALL)
    scheduled_at = JalaliDateTimeField(
        required=False,
        label="ارسال زمان‌بندی‌شده (اختیاری)",
        help_text="خالی = ارسال فوری. SMS.ir حداقل یک ساعت بعد از اکنون را می‌پذیرد.",
    )

    def clean_message_text(self):
        value = (self.cleaned_data.get("message_text") or "").strip()
        if not value:
            raise forms.ValidationError("متن پیامک را بنویسید.")
        return value

    def clean_scheduled_at(self):
        value = self.cleaned_data.get("scheduled_at")
        if value is None:
            return value
        now = timezone.now()
        if value < now + timedelta(hours=1):
            raise forms.ValidationError("زمان ارسال باید حداقل یک ساعت بعد از اکنون باشد.")
        if value > now + timedelta(days=365):
            raise forms.ValidationError("زمان ارسال نمی‌تواند بیشتر از یک سال بعد باشد.")
        return value
