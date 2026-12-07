import json
import uuid

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase
from io import StringIO

from apps.ai_retrieval.models import IndexedArticle, RetrievalGeneration, SearchChunk
from apps.medscape import chunking
from apps.medscape.models import Article


class FakeArticle:
    def __init__(self, pk=1, kind="disease", title="Cardiac Tamponade", sections=(), meta=""):
        self.pk, self.kind, self.title, self.sections, self.meta = pk, kind, title, list(sections), meta


def section(heading, blocks, children=()):
    return {"heading": heading, "blocks": list(blocks), "children": list(children)}


class BlockTextTests(SimpleTestCase):
    def test_every_block_type_becomes_readable_text(self):
        self.assertEqual(chunking._block_text({"type": "paragraph", "text": " A sentence. "}), "A sentence.")
        self.assertEqual(chunking._block_text({"type": "list", "items": ["one", "two"]}), "one\ntwo")
        self.assertEqual(chunking._block_text({"type": "table", "headers": ["Dose", "Route"],
                                               "rows": [["5 mg", "PO"]]}), "Dose | Route\n5 mg | PO")
        self.assertEqual(chunking._block_text({"type": "image", "alt": "ECG", "caption": "ST elevation"}),
                         "ECG ST elevation")
        self.assertEqual(chunking._block_text({"type": "unknown"}), "")


class ChunkShapeTests(SimpleTestCase):
    def chunks(self, article):
        return list(chunking.article_chunks(article, uuid.uuid4()))

    def test_a_short_section_becomes_one_chunk_with_its_heading_path(self):
        article = FakeArticle(sections=[section("Overview", [{"type": "paragraph", "text": "Text."}])])
        rows = self.chunks(article)
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["heading"], "Overview")
        self.assertEqual(rows[0]["heading_path"], ["Overview"])
        self.assertEqual(rows[0]["source_kind"], "topic")
        self.assertEqual(rows[0]["audience"], "general")
        self.assertEqual(rows[0]["ordinal"], 0)

    def test_a_guideline_is_marked_as_such(self):
        article = FakeArticle(kind="guideline", sections=[section("Guidance", [{"type": "paragraph", "text": "Do this."}])])
        self.assertEqual(self.chunks(article)[0]["source_kind"], "guideline")

    def test_nested_sections_keep_their_full_path(self):
        inner = section("Etiology", [{"type": "paragraph", "text": "Cause."}])
        article = FakeArticle(sections=[section("Overview", [], children=[inner])])
        rows = self.chunks(article)
        self.assertEqual(rows[0]["heading_path"], ["Overview", "Etiology"])

    def test_a_long_section_is_split_but_never_loses_text(self):
        paragraph = "word " * 700
        article = FakeArticle(sections=[section("Treatment", [{"type": "paragraph", "text": paragraph}] * 3)])
        rows = self.chunks(article)
        self.assertGreater(len(rows), 1)
        self.assertEqual([row["ordinal"] for row in rows], list(range(len(rows))))
        for row in rows:
            self.assertLessEqual(row["token_count"], 900)  # one paragraph is never split
        self.assertEqual(sum(row["text"].count("word") for row in rows), 2100)

    def test_ids_and_input_hashes_are_stable_for_the_same_generation(self):
        generation = uuid.uuid4()
        article = FakeArticle(sections=[section("Overview", [{"type": "paragraph", "text": "Text."}])])
        first = list(chunking.article_chunks(article, generation))
        second = list(chunking.article_chunks(article, generation))
        self.assertEqual([row["id"] for row in first], [row["id"] for row in second])
        self.assertEqual(first[0]["input_hash"], second[0]["input_hash"])

    def test_editing_the_text_changes_the_content_hash(self):
        before = chunking.content_hash(FakeArticle(sections=[section("A", [{"type": "paragraph", "text": "Old"}])]))
        after = chunking.content_hash(FakeArticle(sections=[section("A", [{"type": "paragraph", "text": "New"}])]))
        self.assertNotEqual(before, after)

    def test_the_source_id_fits_the_chunk_column(self):
        article = FakeArticle(pk=7986)
        self.assertEqual(chunking.source_id(article), "md7986")
        self.assertLessEqual(len(chunking.source_id(article)), 32)

    def test_the_revision_changes_with_the_source(self):
        import datetime
        now = datetime.datetime(2026, 10, 18, tzinfo=datetime.timezone.utc)
        self.assertEqual(chunking.source_fingerprint(10, now, 20), chunking.source_fingerprint(10, now, 20))
        self.assertNotEqual(chunking.source_fingerprint(10, now, 20), chunking.source_fingerprint(11, now, 20))


class BuildCommandTests(TestCase):
    databases = "__all__"

    def setUp(self):
        self.article = Article.objects.create(kind=Article.DISEASE, source_id="1234",
            slug="cardiac-tamponade-1234", title="Cardiac Tamponade",
            sections=[section("Overview", [{"type": "paragraph", "text": "Fluid in the pericardium."}])])
        self.guideline = Article.objects.create(kind=Article.GUIDELINE, source_id="long-guideline-id",
            slug="g-acne-2022a10018l7", title="Acne Vulgaris Management",
            sections=[section("Guidance", [{"type": "paragraph", "text": "Use topical retinoids."}])])

    def run_command(self, *args):
        out = StringIO()
        call_command("build_medscape_index", *args, stdout=out)
        return json.loads(out.getvalue().strip().splitlines()[-1])

    def test_the_command_builds_chunks_full_text_and_bookkeeping(self):
        report = self.run_command()
        self.assertEqual(report["status"], "ready")
        self.assertEqual(report["articles"], 2)
        self.assertEqual(report["chunks"], 2)
        self.assertEqual(report["provider_requests"], 0)
        generation = RetrievalGeneration.objects.get(pk=report["generation"])
        self.assertEqual(generation.chunker_version, chunking.CHUNKER_VERSION)
        self.assertEqual(generation.scope, "full")
        self.assertEqual(sorted(generation.article_ids), ["md%d" % self.article.pk, "md%d" % self.guideline.pk])
        chunks = SearchChunk.objects.filter(generation=generation)
        self.assertEqual(chunks.count(), 2)
        self.assertTrue(all(row.search_document for row in chunks))
        self.assertEqual(IndexedArticle.objects.filter(generation=generation).count(), 2)

    def test_a_pilot_limit_builds_only_that_many_articles(self):
        report = self.run_command("--limit", "1")
        self.assertEqual(report["scope"], "pilot")
        self.assertEqual(report["articles"], 1)
        generation = RetrievalGeneration.objects.get(pk=report["generation"])
        self.assertEqual(len(generation.article_ids), 1)

    def test_dry_run_writes_nothing(self):
        out = StringIO()
        call_command("build_medscape_index", "--dry-run", stdout=out)
        report = json.loads(out.getvalue().strip().splitlines()[-1])
        self.assertTrue(report["dry_run"])
        self.assertEqual(report["chunks"], 2)
        self.assertEqual(RetrievalGeneration.objects.count(), 0)

    def test_a_changed_source_revision_refuses_to_resume(self):
        first = self.run_command()
        Article.objects.create(kind=Article.DISEASE, source_id="999", slug="new-article-999",
                               title="New Article", sections=[section("A", [{"type": "paragraph", "text": "x"}])])
        with self.assertRaisesMessage(CommandError, "MEDSCAPE_RESUME_MISMATCH"):
            self.run_command("--resume", first["generation"])
