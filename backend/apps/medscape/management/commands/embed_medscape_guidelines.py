"""Build and embed the Medscape guidelines corpus."""
from apps.medscape.embedding import MedscapeEmbedCommand


class Command(MedscapeEmbedCommand):
    help = ("Chunks, paid vectors and the HNSW index for Medscape guidelines. "
            "Re-running the same command resumes; --plan counts without spending.")
    kind = "guideline"
