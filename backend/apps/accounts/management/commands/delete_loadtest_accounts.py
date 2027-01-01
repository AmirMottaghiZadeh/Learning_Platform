"""Delete the Locust load-test accounts and their search-credit data.

    python manage.py delete_loadtest_accounts
    python manage.py delete_loadtest_accounts --first 1 --last 20
    python manage.py delete_loadtest_accounts --dry-run

Only the exact names `<prefix><first>` ... `<prefix><last>` are touched
(default `loadtest_1` ... `loadtest_100`). Real users are never deleted by
a broad prefix match. Staff/superuser accounts are skipped and reported.
"""

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.activity.models import ActivityEvent
from apps.ai_wallet.models import CreditEntry, CreditReservation, CreditWallet
from apps.billing.models import Order
from apps.website.models import ActivityLog


class Command(BaseCommand):
    help = "Delete load-test accounts (prefix+first ... prefix+last) and their search-credit wallets."

    def add_arguments(self, parser):
        parser.add_argument("--prefix", default="")
        parser.add_argument("--first", type=int, default=1)
        parser.add_argument("--last", type=int, default=100)
        parser.add_argument("--dry-run", action="store_true", help="List what would be deleted without changing anything.")

    def handle(self, *args, **options):
        prefix = options["prefix"] or settings.LOADTEST_USER_PREFIX
        if not prefix or len(prefix) < 3:
            raise CommandError("Use a username prefix of at least 3 characters.")
        first, last = options["first"], options["last"]
        if first < 1 or last < first or last > 10000:
            raise CommandError("Range must satisfy 1 <= first <= last <= 10000.")

        names = [f"{prefix}{index}" for index in range(first, last + 1)]
        User = get_user_model()
        users = list(User.objects.filter(username__in=names).order_by("username"))
        if not users:
            self.stdout.write(f"No load-test accounts found in {prefix}{first}..{prefix}{last}.")
            return

        skipped = [user.get_username() for user in users if user.is_staff or user.is_superuser]
        targets = [user for user in users if not (user.is_staff or user.is_superuser)]
        if options["dry_run"]:
            self.stdout.write("Would delete: " + ", ".join(user.get_username() for user in targets))
            if skipped:
                self.stdout.write("Would skip (staff/superuser): " + ", ".join(skipped))
            return

        deleted = 0
        for user in targets:
            label = user.get_username()
            with transaction.atomic():
                # Keep paid sales history as a detached record, matching the
                # console's user deletion; unpaid test orders go with the user.
                Order.objects.filter(user=user, status=Order.STATUS_PAID).update(
                    deleted_user_label=f"{label} (load test)"[:160]
                )
                Order.objects.filter(user=user).exclude(status=Order.STATUS_PAID).delete()
                # CreditWallet.owner is SET_NULL, so deleting the user alone
                # would leave orphan wallets and ledger rows behind. Remove
                # the wallet's ledger and usage first, then the wallet.
                for wallet in CreditWallet.objects.filter(owner=user):
                    CreditEntry.objects.filter(wallet=wallet).delete()
                    CreditReservation.objects.filter(wallet=wallet).delete()
                    wallet.delete()
                # Traffic rows are SET_NULL like the wallet; remove the test's
                # views so they do not tally up in activity reports.
                ActivityEvent.objects.filter(user=user).delete()
                ActivityLog.objects.filter(user=user).delete()
                user.delete()
            deleted += 1

        self.stdout.write(f"Deleted {deleted} load-test account(s): " + ", ".join(
            user.get_username() for user in targets))
        if skipped:
            self.stdout.write("Skipped staff/superuser account(s): " + ", ".join(skipped))
