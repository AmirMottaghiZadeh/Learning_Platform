import json

from django.core.management.base import BaseCommand, CommandError

from apps.ai_retrieval.models import RetrievalGeneration, RetrievalHead
from apps.ai_retrieval.portable_media import import_media


class Command(BaseCommand):
    help = "Map portable media vectors to this server's rows. Never calls an embedding API."

    def add_arguments(self, parser):
        parser.add_argument("generation", nargs="?", default="",
            help="Generation id; defaults to the active retrieval head.")
        parser.add_argument("--input", required=True)
        parser.add_argument("--batch-size", type=int, default=256)
        parser.add_argument("--verify-only", action="store_true")
        parser.add_argument("--skip-verify", action="store_true",
            help="Import in one pass without full preflight; resume missing rows. "
                 "Identity, new vectors and the final checksum are still checked.")
        parser.add_argument("--build-index", action="store_true")
        parser.add_argument("--allow-profile-alias", action="store_true",
            help="Accept an archive built with the same model, dimensions and normalization "
                 "through a different endpoint alias or revision.")

    def handle(self, *args, **options):
        try:
            if (not 1 <= options["batch_size"] <= 1024
                    or options["verify_only"] and (options["build_index"] or options["skip_verify"])):
                raise ValueError
            if options["generation"]:
                generation = RetrievalGeneration.objects.get(pk=options["generation"])
            else:
                head = RetrievalHead.objects.filter(active__isnull=False).first()
                if head is None:
                    raise CommandError("NO_ACTIVE_GENERATION")
                generation = head.active
            result = import_media(generation, options["input"], batch_size=options["batch_size"],
                verify_only=options["verify_only"], build_index=options["build_index"],
                skip_verify=options["skip_verify"], allow_profile_alias=options["allow_profile_alias"],
                progress=lambda row: self.stdout.write(json.dumps(row)))
            self.stdout.write(json.dumps(result))
        except CommandError:
            raise
        except Exception as exc:
            raise CommandError("MEDIA_VECTOR_IMPORT_FAILED "
                               f"code={getattr(exc, 'code', 'INVALID_ARCHIVE')} type={type(exc).__name__}") from None
