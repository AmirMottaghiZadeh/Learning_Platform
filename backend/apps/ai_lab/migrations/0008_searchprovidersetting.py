from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion


class Migration(migrations.Migration):

    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("ai_lab", "0007_group_unthreaded_searches"),
    ]

    operations = [
        migrations.CreateModel(
            name="SearchProviderSetting",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("provider", models.CharField(choices=[("gapgpt", "GapGPT — gpt-6-luna"), ("tars", "Tars — qwen3.8-flash")], default="gapgpt", max_length=12)),
                ("encrypted_tars_api_key", models.TextField(blank=True)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                ("updated_by", models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name="+", to=settings.AUTH_USER_MODEL)),
            ],
            options={"verbose_name": "تنظیمات provider سرچ هوشمند", "verbose_name_plural": "تنظیمات provider سرچ هوشمند"},
        ),
    ]
