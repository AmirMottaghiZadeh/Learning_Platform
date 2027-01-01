"""Loads study_content.db (written by export_study_content_db) into this
database: bank questions are added or updated in place (matched on their
study_content id), and each drug's shared study facts are replaced per section and
language, so re-running it is safe. Meant for the server.

    python manage.py import_study_content_db --source /data/study_content.db [--dry-run] [--prune] [--reset]

The source may also be an s3://bucket/key URL (the file export_study_content_db
--upload printed): it is downloaded from the OFFLINE_S3_* bucket first, because
the backend container has no folder the laptop can copy into.

--reset deletes every bank question already on this database before loading, so
the bank ends up holding exactly the file's questions and nothing from an older
build survives. It runs inside the same transaction as the import: a failure
leaves the old bank untouched. Shared study facts are not deleted by --reset.
"""

import tempfile
from pathlib import Path

from django.core.management.base import CommandError

from apps.core import reference_db
from apps.core.management.reference_import import ReferenceImportCommand
from apps.quiz import reference_db as study_db


class Command(ReferenceImportCommand):
    help = "Import quiz questions and shared study facts from a study_content.db reference-data file."
    dataset = study_db.DATASET

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.reset = False

    def add_arguments(self, parser):
        super().add_arguments(parser)
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Delete every bank question on this database before loading the file.",
        )

    def handle(self, *args, **options):
        self.reset = options["reset"]
        # An s3:// source is downloaded to a temporary file first and removed after.
        if str(options["source"]).startswith("s3://"):
            with tempfile.TemporaryDirectory() as tmp:
                try:
                    source = reference_db.local_file(options["source"], Path(tmp))
                except Exception as exc:
                    raise CommandError(f"Cannot download {options['source']}: {exc}") from exc
                self.stdout.write(f"downloaded {options['source']} ({source.stat().st_size / 1_000_000:.1f} MB)")
                super().handle(*args, **{**options, "source": str(source)})
            return
        super().handle(*args, **options)

    def load(self, conn, meta, prune):
        return study_db.load(conn, meta, prune=prune, reset=self.reset, log=self.stdout.write)
