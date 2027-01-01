from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase

from apps.ai_lab.models import ReferenceArticle, ReferenceGeneration, ReferenceSource
from apps.ai_lab.provider import ProviderError
from . import article_scope, chunking, source_links
from .retrieval import HybridRetriever
from .scope import SourceScope

LEXIDRUG_ABBREVIATIONS = "UpToDate Lexidrug clinical abbreviations and age group definitions"
COUNTRY_ABBREVIATIONS = ('Country abbreviations used in "Brand Names: International" field of '
                         "UpToDate Lexidrug monographs")


class ArticleScopeTests(TestCase):
    def setUp(self):
        source = ReferenceSource.objects.create(id="scope-source", backend="sqlite")
        self.generation = ReferenceGeneration.objects.create(
            source=source, source_revision="r1", snapshot_version="v1", extraction_version="EV",
            format_version=1, status="ready", scope="full", expected_articles=9, built_articles=9)
        for source_id, title, directory, related in [
            ("100", "Root article", False, []),
            ("200", "Related topic", False, []),
            ("300", "Linked disease", False, []),
            ("400", "Linked drug monograph", False, []),
            ("500", "Directory topic", True, [{"id": "501", "title": "Child article"}]),
            ("501", "Child article", False, []),
            ("908", COUNTRY_ABBREVIATIONS, False, []),
            ("909", LEXIDRUG_ABBREVIATIONS, False, []),
        ]:
            ReferenceArticle.objects.create(
                generation=self.generation, source_id=source_id, title=title, source_version="v1",
                content_hash="f" * 64, blob_hash="e" * 64, is_directory=directory, related_topics=related,
                raw_block_count=1, eligible_block_count=1, eligible_section_count=1)

    def links_for(self, article):
        return {
            "P1": [
                {"kind": "article", "target_id": "300", "label": "Disease"},
                {"kind": "article", "target_id": "400", "label": "Drug", "drug": True},
                {"kind": "article", "target_id": "777", "label": "Not in generation"},
                {"kind": "article", "target_id": "909", "label": "Abbreviations", "drug": True},
                {"kind": "section", "section_id": "H2", "label": "Same article section"},
                {"kind": "graphic", "target_id": "888", "label": "Figure"},
            ],
            source_links.RELATED: [
                {"kind": "article", "target_id": "200", "label": "Related topic"},
                {"kind": "article", "target_id": "500", "label": "Directory topic"},
                {"kind": "article", "target_id": "908", "label": "Country abbreviations"},
            ],
        }

    def test_scope_is_the_article_its_links_and_related_topics_without_lexidrug_tables(self):
        root = ReferenceArticle.objects.get(generation=self.generation, source_id="100")
        with patch.object(source_links, "load", return_value=self.links_for(root)):
            scope = article_scope.build_article_scope("100", self.generation.pk)
        self.assertEqual(scope[0], "100")
        self.assertEqual(scope, ["100", "200", "300", "400", "501"])
        for excluded in ("908", "909", "777", "500"):
            self.assertNotIn(excluded, scope)

    def test_unknown_or_invalid_article_is_rejected(self):
        for identifier in ("999", "not-a-topic", ""):
            with self.subTest(identifier=identifier):
                with self.assertRaises(ProviderError) as caught:
                    article_scope.build_article_scope(identifier, self.generation.pk)
                self.assertEqual(caught.exception.code, "ARTICLE_SCOPE_NOT_FOUND")

    def test_bind_pins_the_first_bundle_and_never_widens_it(self):
        fake = SimpleNamespace(scope=SourceScope(), generation=SimpleNamespace(
            source_generation=self.generation.pk))
        root = ReferenceArticle.objects.get(generation=self.generation, source_id="100")
        with patch.object(source_links, "load", return_value=self.links_for(root)):
            scope = article_scope.bind_article_scope(fake, "100")
        self.assertEqual(scope, ["100", "200", "300", "400", "501"])
        self.assertTrue(fake.scope.pinned)
        self.assertTrue(HybridRetriever.register_related(fake, "100", "300"))
        self.assertFalse(HybridRetriever.register_related(fake, "100", "999"))
        self.assertFalse(fake.scope.follow("100", "999", limit=6))
        with self.assertRaises(ProviderError) as caught:
            fake.scope.rebind(["100"])
        self.assertEqual(caught.exception.code, "SOURCE_SCOPE_PINNED")
        self.assertTrue(fake.scope.audit()["pinned"])

    def test_article_candidates_are_the_pinned_topics_without_corpus_discovery(self):
        fake = SimpleNamespace(scope=SourceScope(), generation=SimpleNamespace(
            source_generation=self.generation.pk, pk=self.generation.pk))
        root = ReferenceArticle.objects.get(generation=self.generation, source_id="100")
        with patch.object(source_links, "load", return_value=self.links_for(root)):
            article_scope.bind_article_scope(fake, "100")
        rows = HybridRetriever.article_candidates(fake, "anything")
        self.assertEqual([row["id"] for row in rows], ["100", "200", "300", "400", "501"])

    def test_media_exclusion_matches_the_two_lexidrug_tables(self):
        self.assertTrue(article_scope.media.excluded(COUNTRY_ABBREVIATIONS))
        self.assertTrue(article_scope.media.excluded(LEXIDRUG_ABBREVIATIONS))
        self.assertFalse(article_scope.media.excluded("Treatment of hypertension"))


class TokenCountOfflineTests(SimpleTestCase):
    def test_missing_tiktoken_file_uses_local_estimate_without_network(self):
        chunking.tokenizer.cache_clear()
        try:
            with patch.object(chunking, "_tiktoken_cache_file", return_value=None), \
                    patch("tiktoken.get_encoding", side_effect=AssertionError("must not download")):
                self.assertEqual(chunking.token_count(""), 0)
                self.assertGreater(chunking.token_count("دوز وانکومایسین ۱۵ میلی‌گرم"), 0)
                self.assertGreater(chunking.token_count("Vancomycin dosing in adults"), 0)
        finally:
            chunking.tokenizer.cache_clear()

    def test_cached_encoder_file_is_detected_from_the_same_cache_dirs_as_tiktoken(self):
        import os
        import tempfile
        from hashlib import sha1
        with tempfile.TemporaryDirectory() as directory:
            name = sha1(chunking._CL100K_URL.encode()).hexdigest()
            open(os.path.join(directory, name), "wb").write(b"tokenizer-file")
            with patch.dict(os.environ, {"TIKTOKEN_CACHE_DIR": directory}, clear=False):
                self.assertEqual(chunking._tiktoken_cache_file(), os.path.join(directory, name))
            os.unlink(os.path.join(directory, name))
            with patch.dict(os.environ, {"TIKTOKEN_CACHE_DIR": directory}, clear=False):
                self.assertIsNone(chunking._tiktoken_cache_file())


class AskScopeSerializerTests(SimpleTestCase):
    def test_scope_article_id_is_optional_numeric_and_normalized(self):
        from apps.ai_lab.views import AskSerializer
        base = {"question": "سؤال بالینی درباره این مقاله", "model": "luna", "sources": ["uptodate"]}
        default = AskSerializer(data=base)
        self.assertTrue(default.is_valid())
        self.assertIsNone(default.validated_data.get("scope_article_id"))
        valid = AskSerializer(data={**base, "scope_article_id": "12345"})
        self.assertTrue(valid.is_valid())
        self.assertEqual(valid.validated_data["scope_article_id"], "12345")
        self.assertFalse(AskSerializer(data={**base, "scope_article_id": "12a"}).is_valid())