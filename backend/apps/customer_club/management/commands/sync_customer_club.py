from django.core.management.base import BaseCommand

from apps.customer_club.services import sync_members


class Command(BaseCommand):
    help = "Enroll verified-phone learners in the customer club and refresh their names."

    def handle(self, *args, **options):
        count = sync_members()
        self.stdout.write(self.style.SUCCESS(f"Customer club synced: {count} created/updated."))
