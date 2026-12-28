"""Remove the 6-month (180-day) prices of Plus and Pro and make the signup
gift three days instead of thirty."""

from django.db import migrations

PLUS_PRO_SLUGS = ("plus", "pro")
PLUS_PRO_NAMES = ("پلاس", "پرو")


def apply(apps, schema_editor):
    db = schema_editor.connection.alias
    Plan = apps.get_model("billing", "Plan")
    PlanPrice = apps.get_model("billing", "PlanPrice")
    BillingSettings = apps.get_model("billing", "BillingSettings")

    plans = Plan.objects.using(db).filter(slug__in=PLUS_PRO_SLUGS)
    for word in PLUS_PRO_NAMES:
        plans = plans | Plan.objects.using(db).filter(name_fa__contains=word)
    for price in PlanPrice.objects.using(db).filter(plan__in=plans, duration_days=180):
        if price.orders.exists():
            price.is_active = False
            price.save(update_fields=["is_active"])
        else:
            price.delete()

    BillingSettings.objects.using(db).filter(signup_gift_days=30).update(signup_gift_days=3)


class Migration(migrations.Migration):
    dependencies = [("billing", "0014_smart_search_feature")]
    operations = [migrations.RunPython(apply, migrations.RunPython.noop)]
