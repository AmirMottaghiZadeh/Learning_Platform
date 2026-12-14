"""Create the accounts the Locust service signs in with.

The accounts use LOADTEST_USER_PREFIX, which is what makes the backend answer
them with deterministic fake model calls. The command refuses to run unless
LOADTEST_FAKE_PROVIDER is on, so it cannot quietly create accounts that would
spend provider credit.

    python manage.py create_loadtest_accounts --count 20

Prints the JSON list for LOCUST_ACCOUNTS and, on stderr, the comma-separated
primary keys for AI_LAB_USER_IDS.
"""

import json
import secrets

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Create load-test accounts (requires LOADTEST_FAKE_PROVIDER=True)."

    def add_arguments(self, parser):
        parser.add_argument("--count", type=int, default=20)
        parser.add_argument("--prefix", default="")
        parser.add_argument("--password", default="")

    def handle(self, *args, **options):
        if not settings.LOADTEST_FAKE_PROVIDER:
            raise CommandError(
                "Set LOADTEST_FAKE_PROVIDER=True first: these accounts must not reach the paid provider.")
        prefix = options["prefix"] or settings.LOADTEST_USER_PREFIX
        if not prefix or len(prefix) < 3:
            raise CommandError("Use a username prefix of at least 3 characters.")
        count = max(1, min(500, options["count"]))
        password = options["password"] or secrets.token_urlsafe(18)
        User = get_user_model()
        rows, pks = [], []
        for index in range(1, count + 1):
            username = f"{prefix}{index}"
            user, _ = User.objects.get_or_create(username=username)
            user.set_password(password)
            user.is_active = True
            user.save(update_fields=["password", "is_active"])
            rows.append({"username": username, "password": password})
            pks.append(str(user.pk))
        self.stdout.write(json.dumps(rows, ensure_ascii=False))
        self.stderr.write("AI_LAB_USER_IDS=" + ",".join(pks))
