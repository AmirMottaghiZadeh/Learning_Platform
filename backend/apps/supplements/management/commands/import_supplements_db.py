"""Loads the supplement parts written by export_supplements_db into this
database -- the way a server without the pipeline snapshot gets the
monographs. The file is the whole dataset: this database's monographs are
replaced by it. Every part of the export must be there.

    python manage.py import_supplements_db --source /data/supplements --dry-run
    python manage.py import_supplements_db --source /data/supplements
"""

import time

from django.core.management.base import BaseCommand
from django.db import transaction

from apps.supplements import reference_db
from apps.supplements.management.commands.export_supplements_db import DEFAULT_OUT


class _DryRun(Exception):
    pass


class Command(BaseCommand):
    help = "Import the supplement and herbal monographs from the parts written by export_supplements_db."

    def add_arguments(self, parser):
        parser.add_argument(
            "--source",
            default=DEFAULT_OUT,
            help=f"Directory holding supplements.part*.db, or one part (default: {DEFAULT_OUT}).",
        )
        parser.add_argument("--dry-run", action="store_true", help="Run the whole import, then roll it back.")

    def handle(self, *args, **options):
        parts = reference_db.open_parts(options["source"])
        meta = parts[0][1]
        self.stdout.write(f"{reference_db.DATASET}: {len(parts)} parts, exported {meta.get('exported_at', '?')}")
        started = time.monotonic()
        try:
            with transaction.atomic():
                summary = reference_db.load(parts, log=self.stdout.write)
                if options["dry_run"]:
                    raise _DryRun
        except _DryRun:
            self.report(summary)
            self.stdout.write(self.style.WARNING("Dry run: everything above was rolled back."))
            return
        finally:
            for conn, _ in parts:
                conn.close()
        self.report(summary)
        self.stdout.write(self.style.SUCCESS(f"Done in {time.monotonic() - started:.0f}s."))

    def report(self, summary):
        for table, value in summary.items():
            self.stdout.write(f"  {table}: {value}")
