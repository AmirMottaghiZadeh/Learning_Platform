"""Build and embed the Medscape diseases and conditions corpus."""
from apps.medscape.embedding import MedscapeEmbedCommand


class Command(MedscapeEmbedCommand):
    help = ("Chunks, paid vectors and the HNSW index for Medscape diseases and conditions. "
            "Re-running the same command resumes; --plan counts without spending.")
    kind = "disease"
