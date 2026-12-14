"""Loads mcqa_pharm.db (written by build_mcqa_pharm_db) into this database.

    python manage.py import_mcqa_db --source /data/mcqa_pharm.db [--dry-run] [--prune]

The source may also be an s3://bucket/key URL (the file build_mcqa_pharm_db
--upload printed), downloaded from the OFFLINE_S3_* bucket first.

Questions are upserted by uid, so re-running is safe. --prune also deletes
rows this database has that the file does not.
"""

import tempfile
from pathlib import Path

from django.core.management.base import CommandError

from apps.core import reference_db
from apps.core.management.reference_import import ReferenceImportCommand

from ... import mcqa_reference


class Command(ReferenceImportCommand):
    help = "Import MedMCQA pharmacology questions from a mcqa_pharm.db reference-data file."
    dataset = mcqa_reference.DATASET

    def handle(self, *args, **options):
        if str(options["source"]).startswith("s3://"):
            with tempfile.TemporaryDirectory() as tmp:
                try:
                    source = reference_db.local_file(options["source"], Path(tmp))
                except Exception as exc:
                    raise CommandError(f"Cannot download {options['source']}: {exc}") from exc
                self.stdout.write(
                    f"downloaded {options['source']} ({source.stat().st_size / 1_000_000:.1f} MB)"
                )
                super().handle(*args, **{**options, "source": str(source)})
            return
        super().handle(*args, **options)

    def load(self, conn, meta, prune):
        return mcqa_reference.load(conn, meta, prune=prune, log=self.stdout.write)
