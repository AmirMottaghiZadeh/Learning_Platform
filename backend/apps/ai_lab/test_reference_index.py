from io import StringIO
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from unittest.mock import MagicMock, patch
import zlib

from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connection, ProgrammingError
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from apps.core.exceptions import PlatformAPIError
from apps.uptodate import services as utd
from apps.uptodate.tests import _make_snapshot
from . import document, reference_index, retrieval
from .models import ReferenceArticle, ReferenceGeneration, ReferenceParagraph, ReferenceSection, ReferenceSource
from .provider import ProviderError
from .management.commands.verify_reference_index import verify_article


TEXT = "An original source paragraph with enough detail and qualifications to be indexed exactly."


def html(heading="Treatment", text=TEXT):
    return f'<div id="topicText"><p class="headingAnchor" id="H1"><span class="h1">{heading}</span></p><p>{text}</p></div>'


@override_settings(AI_LAB_PREPROCESSED_MODE="prefer")
class ReferenceIndexTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.directory = Path(tmp.name)
        _make_snapshot(tmp.name)
        with sqlite3.connect(self.directory / "fts.db") as db:
            db.execute("DELETE FROM fts WHERE contentId IN ('3852','3853')")
        self.settings = override_settings(UPTODATE_DB_DIR=tmp.name, UPTODATE_MYSQL_URL="")
        self.settings.enable()
        self.addCleanup(self.settings.disable)
        self.addCleanup(utd.close_all)
        self.write_article("3851", html())

    def write_article(self, identifier, body, *, outline="", title="Reference article"):
        data = {"title": title, "bodyHtml": body, "outlineHtml": outline}
        with sqlite3.connect(self.directory / "content.db") as db:
            db.execute("DELETE FROM content WHERE id=?", (identifier,))
            db.execute("INSERT INTO content VALUES (?,?,?)", (identifier, zlib.compress(json.dumps(data).encode()), "v1"))
        utd.close_all()

    def add_title(self, identifier):
        with sqlite3.connect(self.directory / "fts.db") as db:
            db.execute("INSERT INTO fts (title, displayTitle, type, contentId, content) VALUES (?,?,?,?,?)",
                       ("Extra reference", "Extra reference", 1, identifier, ""))
        utd.close_all()

    def build(self, **options):
        output = StringIO()
        call_command("build_reference_index", workers=1, batch_size=2, stdout=output, **options)
        return ReferenceGeneration.objects.latest("started_at")

    def test_complete_generation_is_published_and_served_without_source_html_or_extraction(self):
        generation = self.build()
        self.assertEqual(generation.status, "ready")
        self.assertEqual(ReferenceSource.objects.get().active_generation_id, generation.pk)
        audit = {}
        with override_settings(AI_LAB_PREPROCESSED_MODE="require"), \
                patch.object(utd, "get_topic", side_effect=AssertionError("No source HTML at runtime")), \
                patch.object(retrieval, "extract_article", side_effect=AssertionError("No parsing at runtime")), \
                CaptureQueriesContext(connection) as queries:
            sections = retrieval.read_sections(["3851"], None, audit)
        self.assertEqual(sections[0]["passages"][0].text, TEXT)
        self.assertEqual(audit["preprocessed_articles"], 1)
        self.assertLessEqual(len(queries), 5)
        self.assertTrue(all(query["sql"].lstrip().upper().startswith("SELECT") for query in queries))

    def test_build_and_status_report_missing_snapshot_files_before_touching_index(self):
        secret_directory = self.directory / "private-password-sk-placeholder"
        for status in [False, True]:
            with self.subTest(status=status), override_settings(UPTODATE_DB_DIR=str(secret_directory)), \
                    patch.object(reference_index, "source_stamp") as stamp, \
                    self.assertRaises(CommandError) as caught:
                call_command("build_reference_index", status=status, stdout=StringIO())
            message = str(caught.exception)
            self.assertIn("SOURCE_FILES_MISSING: content.db, fts.db", message)
            self.assertNotIn("info.json", message)
            self.assertIn("UPTODATE_DB_DIR", message)
            self.assertNotIn(str(secret_directory), message)
            stamp.assert_not_called()
        self.assertEqual(ReferenceGeneration.objects.count(), 0)

    def test_build_and_status_accept_snapshot_without_optional_metadata(self):
        (self.directory / "info.json").unlink()
        utd.close_all()
        output = StringIO()
        call_command("build_reference_index", status=True, stdout=output)
        self.assertIn("No compatible active generation", output.getvalue())
        generation = self.build()
        self.assertEqual(generation.status, "ready")
        self.assertEqual(generation.snapshot_version, "")
        self.assertEqual(reference_index.active_generation(reference_index.source_stamp()), generation.pk)
        output = StringIO()
        call_command("build_reference_index", status=True, stdout=output)
        self.assertIn(f"Ready generation={generation.pk}", output.getvalue())
        self.assertTrue(verify_article("3851", generation, 1)["reader_matches_legacy"])

    def test_missing_metadata_revision_is_stable_and_detects_metadata_and_database_changes(self):
        metadata = self.directory / "info.json"
        saved = metadata.read_bytes()
        metadata.unlink()
        first = reference_index.source_stamp()
        self.assertEqual(first, reference_index.source_stamp())
        database = self.directory / "content.db"
        previous = database.stat()
        self.write_article("3851", html(text=TEXT + " A changed source without metadata."))
        # Model a published snapshot with a new timestamp deterministically,
        # including filesystems whose clock resolution merges rapid writes.
        os.utime(database, ns=(previous.st_atime_ns, previous.st_mtime_ns + 1_000_000_000))
        updated = reference_index.source_stamp()
        self.assertNotEqual(first.revision, updated.revision)
        self.assertEqual(first.identity, updated.identity)
        metadata.write_bytes(saved)
        restored = reference_index.source_stamp()
        self.assertNotEqual(updated.revision, restored.revision)
        metadata.unlink()
        self.assertEqual(updated, reference_index.source_stamp())

    def test_parallel_build_accepts_snapshot_without_optional_metadata(self):
        (self.directory / "info.json").unlink()
        call_command("build_reference_index", workers=2, batch_size=20, stdout=StringIO())
        generation = ReferenceGeneration.objects.latest("started_at")
        self.assertEqual(generation.status, "ready")
        self.assertEqual(generation.built_articles, 1)
        self.assertEqual(reference_index.active_generation(reference_index.source_stamp()), generation.pk)

    def test_present_metadata_keeps_the_existing_revision_contract(self):
        directory = self.directory.resolve()
        stamps = {}
        for name in ["content.db", "fts.db", "info.json"]:
            info = (directory / name).stat()
            stamps[name] = [info.st_size, info.st_mtime_ns, info.st_ino]
        version = str(json.loads((directory / "info.json").read_text()).get("version", ""))
        self.assertEqual(reference_index.source_stamp().revision, reference_index._hash([version, stamps]))

    def test_invalid_present_metadata_is_not_treated_as_an_absent_file(self):
        (self.directory / "info.json").write_text("invalid metadata")
        with self.assertRaises(json.JSONDecodeError):
            reference_index.source_stamp()

    def test_unexpected_build_error_reports_stage_and_type_without_exception_message(self):
        private_message = "mysql://private-user:private-password@private-host/private-db"
        with patch.object(reference_index, "source_stamp", side_effect=ValueError(private_message)), \
                self.assertRaises(CommandError) as caught:
            call_command("build_reference_index", status=True, stdout=StringIO())
        message = str(caught.exception)
        self.assertIn("stage=source_stamp; error=ValueError", message)
        self.assertNotIn(private_message, message)

    def test_partial_build_without_metadata_can_resume_and_source_change_invalidates_it(self):
        (self.directory / "info.json").unlink()
        self.add_title("3852")
        self.write_article("3852", html(text=TEXT + " Another source without metadata."))
        stamp = reference_index.source_stamp()
        ids = reference_index.source_article_ids()
        generation = reference_index.begin_generation(stamp, ids)
        blob = reference_index.source_blobs(["3851"], stamp.version)[0]
        reference_index.persist_documents(generation, [document.prepare_blob(blob)])
        complete = self.build(resume=generation.pk)
        self.assertEqual(complete.built_articles, 2)
        self.write_article("3852", html(text=TEXT + " Updated after indexing without metadata."))
        self.assertIsNone(reference_index.active_generation(reference_index.source_stamp()))

    def test_mysql_status_does_not_require_local_snapshot_files(self):
        stamp = reference_index.SourceStamp("a" * 64, "b" * 64, "v1", "mysql")
        with override_settings(UPTODATE_DB_DIR="/missing/local/snapshot", UPTODATE_MYSQL_URL="mysql://fixture:private@source.example/references"), \
                patch.object(reference_index, "source_stamp", return_value=stamp), \
                patch.object(reference_index, "active_generation", return_value=None):
            output = StringIO()
            call_command("build_reference_index", status=True, stdout=output)
        self.assertIn("No compatible active generation", output.getvalue())

    def test_prepared_output_exactly_matches_legacy_sections_previews_ids_and_targets(self):
        with override_settings(AI_LAB_PREPROCESSED_MODE="off"):
            expected = retrieval.read_sections(["3851"], None, {})
        self.build()
        actual = retrieval.read_sections(["3851"], None, {})
        self.assertEqual(actual, expected)

    def test_nested_outline_keeps_structural_parent_even_without_parent_paragraphs(self):
        body = '<div id="topicText"><p class="headingAnchor" id="H1"><span class="h1">Treatment</span></p>' \
               '<p class="headingAnchor" id="H2"><span class="h2">Children</span></p><p>' + TEXT + '</p></div>'
        outline = '<ul><li><a id="outline-link-H1">Treatment</a><ul><li><a id="outline-link-H2">Children</a></li></ul></li></ul>'
        self.write_article("3851", body, outline=outline)
        self.build()
        child = ReferenceSection.objects.get(source_id="H2")
        self.assertEqual(child.heading_path, ["Treatment", "Children"])
        self.assertEqual(child.parent.source_id, "H1")
        self.assertIsNone(child.parent.retrieval_order)
        self.assertTrue(child.hierarchy_known)

    def test_all_source_blocks_and_exclusion_reasons_are_saved_without_changing_visible_menu(self):
        body = '<div id="topicText"><p class="headingAnchor" id="H1"><span class="h1">Treatment</span></p>' \
               '<p>Short.</p><p>' + TEXT + '</p><p>' + ('x' * 6001) + '</p></div>'
        self.write_article("3851", body)
        with override_settings(AI_LAB_PREPROCESSED_MODE="off"):
            legacy = retrieval.read_sections(["3851"], None, {})
        self.build()
        self.assertEqual(set(ReferenceParagraph.objects.values_list("exclusion_reason", flat=True)), {"", "too_short", "too_long"})
        self.assertEqual(ReferenceParagraph.objects.count(), 3)
        self.assertEqual(retrieval.read_sections(["3851"], None, {}), legacy)

    def test_short_dose_line_in_a_monograph_keeps_its_retrieval_number(self):
        # A monograph's dose line and its indication label are shorter than the
        # generic 40-character floor; only the dose keeps a retrieval_number.
        body = ('<div id="topicText"><p class="headingAnchor" id="H1"><span class="h1">Dosing: Adult</span></p>'
                '<p>ConditionY:</p><p>Oral: 400 to 600 mg once (Ref).</p></div>')
        self.write_article("3851", body, title="Fixturemed: Drug information")
        self.build()
        dose = ReferenceParagraph.objects.get(text="Oral: 400 to 600 mg once (Ref).")
        self.assertIsNotNone(dose.retrieval_number)
        self.assertEqual(dose.exclusion_reason, "")
        label = ReferenceParagraph.objects.get(text="ConditionY:")
        self.assertIsNone(label.retrieval_number)
        self.assertEqual(label.exclusion_reason, "too_short")

    def test_retrieval_order_follows_first_eligible_block_not_structural_order(self):
        body = '<div id="topicText"><p class="headingAnchor" id="H1"><span class="h1">First</span></p><p>Short</p>' \
               '<p class="headingAnchor" id="H2"><span class="h1">Second</span></p><p>' + TEXT + '</p>' \
               '<p class="headingAnchor" id="H1"><span class="h1">First</span></p><p>' + TEXT + '</p></div>'
        self.write_article("3851", body)
        with override_settings(AI_LAB_PREPROCESSED_MODE="off"):
            legacy = retrieval.read_sections(["3851"], None, {})
        self.build()
        self.assertEqual(retrieval.read_sections(["3851"], None, {}), legacy)
        self.assertEqual([section["heading"] for section in legacy], ["Second", "First"])

    def test_more_than_sixty_sections_are_preserved_but_current_menu_remains_compatible(self):
        body = '<div id="topicText">' + ''.join(f'<p class="headingAnchor" id="H{n}"><span class="h1">Section {n}</span></p><p>{TEXT}</p>' for n in range(65)) + '</div>'
        self.write_article("3851", body)
        with override_settings(AI_LAB_PREPROCESSED_MODE="off"):
            legacy = retrieval.read_sections(["3851"], None, {})
        self.build()
        self.assertEqual(ReferenceSection.objects.count(), 65)
        self.assertEqual(ReferenceParagraph.objects.count(), 65)
        audit = {}
        self.assertEqual(retrieval.read_sections(["3851"], None, audit), legacy)
        self.assertEqual(len(legacy), 60)
        self.assertTrue(audit["limited"])

    def test_navigation_directory_and_full_monograph_with_same_placeholder_are_distinct(self):
        body = '<div id="formulinkBodyPlaceholder"></div><ul><li><a class="drug" data-topicid="8786" onclick="untrusted()">Drug name</a></li></ul>'
        self.write_article("3851", body)
        self.build()
        article = ReferenceArticle.objects.get()
        self.assertTrue(article.is_directory)
        self.assertFalse(article.paragraphs.filter(retrieval_number__isnull=False).exists())
        audit = {}
        self.assertEqual(retrieval.read_sections(["3851"], None, audit), [])
        self.assertEqual(audit["related_topics"], [{"id": "8786", "title": "Drug name"}])
        self.assertNotIn("limited", audit)
        self.write_article("3851", body + '<div id="F100"><h2>Adverse Reactions</h2><p>' + TEXT + '</p></div>')
        self.build()
        self.assertFalse(ReferenceArticle.objects.latest("generation__started_at").is_directory)

    def test_permission_is_checked_before_index_or_source_access(self):
        with patch.object(retrieval, "require_feature", side_effect=PlatformAPIError("Denied", status_code=402)), \
                patch.object(reference_index, "read_sections") as read:
            with self.assertRaises(PlatformAPIError):
                retrieval.read_sections(["3851"], None, {})
        read.assert_not_called()

    def test_source_change_invalidates_prepared_data_and_prefer_falls_back_to_current_source(self):
        self.build()
        self.write_article("3851", html(text=TEXT + ' A new qualification.'))
        with override_settings(AI_LAB_PREPROCESSED_MODE="require"), self.assertRaisesMessage(ProviderError, "REFERENCE_INDEX_NOT_READY"):
            retrieval.read_sections(["3851"], None, {})
        audit = {}
        sections = retrieval.read_sections(["3851"], None, audit)
        self.assertIn('A new qualification.', sections[0]["passages"][0].text)
        self.assertEqual(audit["preprocessing_fallbacks"], 1)

    def test_failed_refresh_never_replaces_the_previous_active_generation(self):
        original = self.build()
        self.add_title("3852")
        with self.assertRaisesMessage(CommandError, "INDEX_BUILD_INCOMPLETE"):
            self.build()
        self.assertEqual(ReferenceSource.objects.get().active_generation_id, original.pk)
        self.assertEqual(ReferenceGeneration.objects.latest("started_at").status, "failed")

    def test_resume_skips_committed_articles_and_completes_the_manifest(self):
        self.add_title("3852")
        self.write_article("3852", html(text=TEXT + ' Another source.'))
        stamp = reference_index.source_stamp()
        ids = reference_index.source_article_ids()
        generation = reference_index.begin_generation(stamp, ids)
        blob = reference_index.source_blobs(["3851"], stamp.version)[0]
        reference_index.persist_documents(generation, [document.prepare_blob(blob)])
        completed = self.build(resume=generation.pk)
        self.assertEqual(completed.pk, generation.pk)
        self.assertEqual(completed.built_articles, 2)
        self.assertEqual(completed.articles.count(), 2)
        self.assertEqual(ReferenceParagraph.objects.count(), 2)
        with override_settings(AI_LAB_PREPROCESSED_MODE="off"):
            legacy = retrieval.read_sections(ids, None, {})
        self.assertEqual(retrieval.read_sections(ids, None, {}), legacy)

    def test_partial_build_cannot_be_activated_and_is_not_served(self):
        self.add_title("3852")
        self.write_article("3852", html())
        with self.assertRaisesMessage(CommandError, "PARTIAL_INDEX_REQUIRES_NO_ACTIVATE"):
            self.build(limit=1)
        partial = self.build(limit=1, no_activate=True)
        self.assertEqual(partial.scope, "partial")
        self.assertIsNone(ReferenceSource.objects.get().active_generation_id)
        self.assertIsNone(reference_index.active_generation(reference_index.source_stamp()))

    def test_missing_database_schema_falls_back_only_when_configured(self):
        with patch.object(reference_index, "active_generation", side_effect=ProgrammingError("private database details")):
            self.assertTrue(retrieval.read_sections(["3851"], None, {}))
            with override_settings(AI_LAB_PREPROCESSED_MODE="require"), self.assertRaisesMessage(ProviderError, "REFERENCE_INDEX_UNAVAILABLE"):
                retrieval.read_sections(["3851"], None, {})

    def test_changed_extractor_version_or_format_is_never_served(self):
        generation = self.build()
        ReferenceGeneration.objects.filter(pk=generation.pk).update(format_version=999)
        with override_settings(AI_LAB_PREPROCESSED_MODE="require"), self.assertRaisesMessage(ProviderError, "REFERENCE_INDEX_NOT_READY"):
            retrieval.read_sections(["3851"], None, {})

    def test_unchanged_full_build_is_reused_without_reprocessing(self):
        original = self.build()
        with patch("apps.ai_lab.management.commands.build_reference_index.prepare_blob_outcome", side_effect=AssertionError("No redundant extraction")):
            self.build()
        self.assertEqual(ReferenceGeneration.objects.count(), 1)
        self.assertEqual(ReferenceSource.objects.get().active_generation_id, original.pk)

    def test_non_numeric_source_ids_are_preserved_and_indexed(self):
        self.add_title("grades1.html")
        self.write_article("grades1.html", html())
        self.build()
        audit = {}
        sections = retrieval.read_sections(["grades1.html"], None, audit)
        self.assertEqual(sections[0]["passages"][0].target["params"]["id"], "grades1.html")
        self.assertEqual(audit["preprocessed_articles"], 1)

    def test_full_verifier_checks_storage_as_well_as_visible_legacy_output(self):
        generation = self.build()
        valid = verify_article("3851", generation, 1)
        self.assertTrue(valid["storage_matches_source"])
        self.assertTrue(valid["reader_matches_legacy"])
        ReferenceParagraph.objects.update(text="Changed source paragraph that is not the original text.")
        changed = verify_article("3851", generation, 1)
        self.assertFalse(changed["storage_matches_source"])
        self.assertFalse(changed["reader_matches_legacy"])

    def test_mysql_reused_versions_still_detect_changed_compressed_content(self):
        self.build()
        original = reference_index.source_stamp()
        mysql_stamp = reference_index.SourceStamp(original.identity, original.revision, original.version, "mysql")
        remote = MagicMock()
        remote.cursor.return_value.__enter__.return_value.fetchone.return_value = {"blob_hash": "changed"}
        with patch.object(reference_index, "source_stamp", return_value=mysql_stamp), patch.object(reference_index, "mysql_source_connection", return_value=remote):
            with override_settings(AI_LAB_PREPROCESSED_MODE="require"), self.assertRaisesMessage(ProviderError, "REFERENCE_INDEX_STALE"):
                retrieval.read_sections(["3851"], None, {})
            remote.cursor.return_value.__enter__.return_value.fetchone.return_value = {"blob_hash": ReferenceArticle.objects.get().blob_hash}
            audit = {}
            self.assertTrue(retrieval.read_sections(["3851"], None, audit))
            self.assertEqual(audit["preprocessed_articles"], 1)
        remote.cursor.return_value.__enter__.return_value.execute.assert_called_with(
            "SELECT SHA2(gzip, 256) AS blob_hash FROM content WHERE id = %s", ("3851",))

    def test_mysql_source_identity_excludes_connection_credentials(self):
        remote = MagicMock()
        remote.cursor.return_value.__enter__.return_value.fetchone.return_value = {"value": "snapshot-one"}
        with patch.object(reference_index, "mysql_source_connection", return_value=remote):
            with override_settings(UPTODATE_MYSQL_URL="mysql://first:private-one@source.example:3306/references"):
                first = reference_index.source_stamp()
            with override_settings(UPTODATE_MYSQL_URL="mysql://second:private-two@source.example:3306/references"):
                second = reference_index.source_stamp()
        self.assertEqual(first, second)
        self.assertNotIn("private", first.identity)

    def test_mysql_checks_use_autocommit_and_a_connection_per_thread(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier, local

        barrier = Barrier(2)
        connections = [MagicMock(), MagicMock()]
        def read(_):
            first = reference_index.mysql_source_connection()
            barrier.wait(timeout=5)
            self.assertIs(first, reference_index.mysql_source_connection())
            return first
        with override_settings(UPTODATE_MYSQL_URL="mysql://user:private@source.example/references"), \
                patch.object(reference_index, "_source_local", local()), \
                patch.object(reference_index.pymysql, "connect", side_effect=connections) as connect:
            with ThreadPoolExecutor(max_workers=2) as executor:
                results = list(executor.map(read, range(2)))
        self.assertIsNot(results[0], results[1])
        self.assertEqual(connect.call_count, 2)
        self.assertTrue(all(call.kwargs["autocommit"] for call in connect.call_args_list))
        self.assertTrue(all(call.kwargs["read_timeout"] == 10 for call in connect.call_args_list))

    def test_conflicting_builder_does_not_change_active_generation(self):
        original = self.build()
        with patch.object(reference_index, "acquire_build_lock", side_effect=ProviderError("REFERENCE_INDEX_BUILD_BUSY")), \
                self.assertRaisesMessage(CommandError, "REFERENCE_INDEX_BUILD_BUSY"):
            self.build(force=True)
        self.assertEqual(ReferenceSource.objects.get().active_generation_id, original.pk)
        self.assertEqual(ReferenceGeneration.objects.count(), 1)


class RequestSnapshotTests(SimpleTestCase):
    """A search validated freshness 6-8 times, each costing a MySQL read and a
    Postgres read. One request must reuse a single stamp and generation and
    still be able to force a fresh check before the answer leaves."""

    def setUp(self):
        self.stamp = reference_index.SourceStamp("identity", "revision", "version", "mysql")

    def test_one_request_reads_the_stamp_and_generation_once(self):
        with patch.object(reference_index, "_read_source_stamp", return_value=self.stamp) as read_stamp, \
                patch.object(reference_index, "_read_active_generation", return_value="generation") as read_generation:
            with reference_index.request_snapshot():
                first = reference_index.source_stamp()
                second = reference_index.source_stamp()
                self.assertIs(first, second)
                self.assertEqual(reference_index.active_generation(first), "generation")
                self.assertEqual(reference_index.active_generation(second), "generation")
                self.assertEqual(read_stamp.call_count, 1)
                self.assertEqual(read_generation.call_count, 1)
                reference_index.source_stamp(fresh=True)
                reference_index.active_generation(first, fresh=True)
                self.assertEqual(read_stamp.call_count, 2)
                self.assertEqual(read_generation.call_count, 2)

    def test_outside_a_request_every_call_reads_the_source(self):
        with patch.object(reference_index, "_read_source_stamp", return_value=self.stamp) as read_stamp:
            reference_index.source_stamp()
            reference_index.source_stamp()
        self.assertEqual(read_stamp.call_count, 2)

    def test_the_memo_does_not_reuse_a_generation_for_a_different_stamp(self):
        other = reference_index.SourceStamp("identity", "other", "version", "mysql")
        with patch.object(reference_index, "_read_source_stamp", return_value=self.stamp), \
                patch.object(reference_index, "_read_active_generation", side_effect=["first", "second"]) as read:
            with reference_index.request_snapshot():
                self.assertEqual(reference_index.active_generation(self.stamp), "first")
                self.assertEqual(reference_index.active_generation(other), "second")
        self.assertEqual(read.call_count, 2)
