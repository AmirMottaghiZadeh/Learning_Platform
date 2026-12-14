import json
import uuid
from unittest.mock import patch

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import SimpleTestCase, TestCase, override_settings
from io import StringIO

from apps.ai_lab.provider import ProviderError
from apps.ai_retrieval import sources
from apps.ai_retrieval.models import IndexedArticle, RetrievalGeneration, SearchChunk
from apps.medscape import chunking
from apps.medscape.models import Article


class FakeArticle:
    def __init__(self, pk=1, kind="disease", title="Cardiac Tamponade", sections=(), meta="", slug=None):
        self.pk, self.kind, self.title, self.sections, self.meta = pk, kind, title, list(sections), meta
        self.slug = slug or f"{title.lower().replace(' ', '-')}-{pk}"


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

    def test_the_source_id_is_derived_from_the_slug_not_the_row_id(self):
        # Local and production databases must agree on the key, so an archive
        # built here imports there even if the row ids drifted.
        here = FakeArticle(pk=1, slug="cardiac-tamponade-7986")
        there = FakeArticle(pk=7986, slug="cardiac-tamponade-7986")
        other = FakeArticle(pk=1, slug="acne-vulgaris-1234")
        self.assertEqual(chunking.source_id(here), chunking.source_id(there))
        self.assertNotEqual(chunking.source_id(here), chunking.source_id(other))
        self.assertTrue(chunking.source_id(here).startswith("md"))
        self.assertLessEqual(len(chunking.source_id(here)), 32)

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
        self.assertEqual(sorted(generation.article_ids), sorted(
            [chunking.source_id(self.article), chunking.source_id(self.guideline)]))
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

    def test_both_kinds_share_one_revision_and_keep_their_own_generation(self):
        disease = self.run_command("--kind", "disease")
        guideline = self.run_command("--kind", "guideline")
        self.assertNotEqual(disease["generation"], guideline["generation"])
        first = RetrievalGeneration.objects.get(pk=disease["generation"])
        second = RetrievalGeneration.objects.get(pk=guideline["generation"])
        # One import, one revision: rebuilding either kind later invalidates both.
        self.assertEqual(first.source_revision, second.source_revision)
        self.assertEqual(first.source_generation, second.source_generation)
        self.assertEqual(second.article_ids, [chunking.source_id(self.guideline)])
        self.assertEqual(second.chunk_count, 1)

    def test_a_rerun_finds_the_same_generation_and_does_not_duplicate_chunks(self):
        first = self.run_command()
        second = self.run_command()
        self.assertEqual(first["generation"], second["generation"])
        self.assertTrue(second["already_built"])
        self.assertEqual(RetrievalGeneration.objects.count(), 1)
        self.assertEqual(SearchChunk.objects.count(), 2)

    @override_settings(UPTODATE_DB_DIR="/nonexistent/uptodate")
    def test_a_medscape_generation_is_validated_against_its_own_source(self):
        report = self.run_command()
        generation = RetrievalGeneration.objects.get(pk=report["generation"])
        with patch.object(sources, "MEDSCAPE_RECHECK_SECONDS", 0):
            # No UpToDate snapshot exists here; the Medscape source is enough.
            sources.check(generation)
            Article.objects.create(kind=Article.DISEASE, source_id="999", slug="new-article-999",
                                   title="New Article", sections=[section("A", [{"type": "paragraph", "text": "x"}])])
            with self.assertRaisesMessage(ProviderError, "REFERENCE_INDEX_STALE"):
                sources.check(generation)


class EmbedCommandTests(TestCase):
    databases = "__all__"

    def setUp(self):
        Article.objects.create(kind=Article.DISEASE, source_id="1234", slug="cardiac-tamponade-1234",
            title="Cardiac Tamponade",
            sections=[section("Overview", [{"type": "paragraph", "text": "Fluid in the pericardium."}])])
        Article.objects.create(kind=Article.GUIDELINE, source_id="long-guideline-id",
            slug="g-acne-2022a10018l7", title="Acne Vulgaris Management",
            sections=[section("Guidance", [{"type": "paragraph", "text": "Use topical retinoids."}])])

    def run_command(self, name, *args):
        out = StringIO()
        call_command(name, *args, stdout=out)
        return [json.loads(line) for line in out.getvalue().strip().splitlines() if line.startswith("{")]

    def test_plan_counts_a_kind_without_writing_or_paying(self):
        report = self.run_command("embed_medscape_guidelines", "--plan")[-1]
        self.assertTrue(report["plan"])
        self.assertEqual(report["kind"], "guideline")
        self.assertEqual(report["chunks"], 1)
        self.assertGreater(report["tokens"], 0)
        self.assertEqual(RetrievalGeneration.objects.count(), 0)

    def test_chunks_only_reports_the_measured_budget_and_stops_before_the_paid_step(self):
        lines = self.run_command("embed_medscape_diseases", "--chunks-only")
        budget = next(line for line in lines if "tokens_paid" in line)
        self.assertEqual(budget["chunks"], 1)
        self.assertEqual(budget["unique_inputs"], 1)
        self.assertEqual(budget["max_inputs"], 1)
        self.assertEqual(budget["max_tokens"], RetrievalGeneration.objects.get().embedding_tokens)
        self.assertTrue(lines[-1]["chunks_only"])
        generation = RetrievalGeneration.objects.get()
        self.assertFalse(generation.embedding_ready)
        self.assertEqual(generation.embedding_requests_used, 0)
        self.assertEqual(generation.embedding_tokens_reserved, 0)

    def test_each_kind_has_its_own_command(self):
        disease = self.run_command("embed_medscape_diseases", "--chunks-only")[-1]
        guideline = self.run_command("embed_medscape_guidelines", "--chunks-only")[-1]
        self.assertEqual(RetrievalGeneration.objects.count(), 2)
        self.assertNotEqual(disease["generation"], guideline["generation"])
        self.assertEqual((disease["chunks"], guideline["chunks"]), (1, 1))
        self.assertTrue(SearchChunk.objects.filter(generation_id=disease["generation"],
                                                   source_kind="topic").exists())
        self.assertTrue(SearchChunk.objects.filter(generation_id=guideline["generation"],
                                                   source_kind="guideline").exists())
