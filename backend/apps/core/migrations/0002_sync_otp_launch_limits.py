"""Raise the stored limits for a sign-up burst.

The /manage/ row wins over the environment's defaults, so a deployment that
already has one would keep the old per-address caps after the defaults change.
This aligns the stored values with the new defaults: a hundred people signing
up together can share a handful of carrier addresses, while the per-number
limits -- untouched here -- are what protect the SMS credit.

Only the keys below are written; anything else the operator set stays.
"""

from django.db import migrations

OTP = {"max_per_ip_per_window": 100}
RATES = {
    "auth_otp_request": "300/hour",
    "auth_otp_verify": "300/hour",
    "auth_password_set": "300/hour",
}
PREVIOUS_OTP = {"max_per_ip_per_window": 10}
PREVIOUS_RATES = {
    "auth_otp_request": "20/hour",
    "auth_otp_verify": "30/hour",
    "auth_password_set": "10/hour",
}


def forwards(apps, schema_editor):
    RateLimitSettings = apps.get_model("core", "RateLimitSettings")
    row = RateLimitSettings.objects.first()
    if row is None:
        return
    otp = dict(row.otp or {})
    otp.update(OTP)
    rates = dict(row.rates or {})
    rates.update(RATES)
    row.otp, row.rates = otp, rates
    row.save(update_fields=["otp", "rates"])


def backwards(apps, schema_editor):
    """Undo only the values this migration set; an operator's own choice stays."""
    RateLimitSettings = apps.get_model("core", "RateLimitSettings")
    row = RateLimitSettings.objects.first()
    if row is None:
        return
    otp = dict(row.otp or {})
    rates = dict(row.rates or {})
    if otp.get("max_per_ip_per_window") == OTP["max_per_ip_per_window"]:
        otp["max_per_ip_per_window"] = PREVIOUS_OTP["max_per_ip_per_window"]
    for key, value in RATES.items():
        if rates.get(key) == value:
            rates[key] = PREVIOUS_RATES[key]
    row.otp, row.rates = otp, rates
    row.save(update_fields=["otp", "rates"])


class Migration(migrations.Migration):

    dependencies = [("core", "0001_rate_limit_settings")]

    operations = [migrations.RunPython(forwards, backwards)]
