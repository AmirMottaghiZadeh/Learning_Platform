import sqlite3
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase, override_settings

from apps.ai_retrieval import media
from apps.uptodate import services as uptodate
from . import resource_lookup as lookup, services, test_reference_index as fixtures
from .provider import ProviderError


@override_settings(AI_LAB_RESPONSE_CACHE_ENABLED=False, AI_LAB_SEARCH_ENGINE="hybrid")
class DiscoveryTests(TestCase):
    # HybridRetriever reads the active generation head from the reference
    # database, so the test must be allowed to touch that alias.
    databases = "__all__"
    setUp = fixtures.ReferenceIndexTests.setUp
    write_article = fixtures.ReferenceIndexTests.write_article

    def test_catalog_article_opens_without_paragraph_index_or_writer(self):
        with patch.object(lookup, "chat", return_value=({"requests": [
                {"kind": "article", "query": "Hypertension in adults"}]}, {})) as planner:
            part, = services.answer("مقاله فشار خون بزرگسالان رو می‌خوام", "luna", ["uptodate"], [], None)["parts"]
        self.assertEqual(planner.call_count, 1)
        self.assertEqual(part["result_type"], "resources")
        self.assertEqual(part["status"], "answered")
        item, = part["items"]
        self.assertEqual(item["target"], {"screen": "uptodateArticle",
                         "params": {"id": "3851", "title": "Hypertension in adults"}})
        self.assertEqual(item["quote"], "")
        self.assertIsNotNone(uptodate.get_topic("3851"))

    def test_guideline_directory_and_missing_sibling_are_reported_individually(self):
        title = "Society guideline links: Hypertension"
        self.write_article("4100", fixtures.html(), title=title)
        with sqlite3.connect(self.directory / "fts.db") as db:
            db.execute("INSERT INTO fts VALUES (?,?,?,?,?)", (title, title, 1, "4100", ""))
        def model(alias, prompt, data, tokens):
            if prompt == lookup.PLAN:
                self.assertEqual(data["history"], ["فشار خون"])
                return {"requests": [{"kind": "guideline", "query": "hypertension"},
                                     {"kind": "article", "query": "xxunlistedxx"}]}, {}
            self.assertEqual(prompt, lookup.SELECT)
            candidates = data["requests"][0]["candidates"]
            self.assertEqual([c["article"] for c in candidates], [title])
            return {"matches": [["0"], []]}, {}
        with patch.object(lookup, "chat", side_effect=model):
            part, = services.answer("گایدلاینش رو معرفی کن و اون مقاله رو هم بده", "luna", ["uptodate"],
                                    ["فشار خون"], None)["parts"]
        self.assertEqual(part["status"], "partial")
        self.assertEqual(part["items"][0]["resource_kind"], "guideline_directory")
        self.assertEqual(part["missing_resources"], [{"kind": "article", "query": "xxunlistedxx"}])

    build = fixtures.ReferenceIndexTests.build

    def test_text_algorithm_section_opens_at_its_own_anchor(self):
        self.write_article("3851", fixtures.html(heading="Treatment algorithm"), title="Hypertension in adults")
        self.build()
        def model(alias, prompt, data, tokens):
            if prompt == lookup.PLAN:
                return {"requests": [{"kind": "algorithm", "query": "hypertension"}]}, {}
            menu = data["requests"][0]["candidates"]
            self.assertEqual(menu[0]["label"], "Treatment algorithm")
            return {"matches": [["0"]]}, {}
        with patch.object(lookup, "chat", side_effect=model):
            part, = services.answer("الگوریتم درمانی فشارخون رو میخوام", "luna", ["uptodate"], [], None)["parts"]
        item, = part["items"]
        self.assertEqual(item["target"]["params"]["sectionId"], "H1")
        self.assertEqual((item["section"], item["quote"]), ("Treatment algorithm", ""))

    def test_unavailable_figure_does_not_start_a_paragraph_answer(self):
        self.build()
        with patch.object(lookup, "chat", return_value=({"requests": [{"kind": "image", "query": "hypertension"}]}, {})):
            part, = services.answer("عکس فشارخون را نشان بده", "luna", ["uptodate"], [], None)["parts"]
        self.assertEqual((part["status"], part["items"]), ("not_found", []))

    def test_no_guideline_never_returns_a_general_article(self):
        with patch.object(lookup, "chat", return_value=({"requests": [{"kind": "guideline", "query": "hypertension"}]}, {})):
            part, = services.answer("گایدلاین برای فشارخون میخوام", "luna", ["uptodate"], [], None)["parts"]
        self.assertEqual((part["status"], part["items"]), ("not_found", []))

    def test_clinical_algorithm_mention_continues_to_clinical_writer(self):
        question = "طبق الگوریتم، چه موقع باید ارجاع داد؟"
        def clinical(text, *args, **kwargs):
            self.assertEqual(text, question)
            self.assertFalse(media.requested(text))
            return {"parts": [], "stages": [], "warnings": []}
        with patch.object(lookup, "chat", return_value=({"requests": []}, {})), \
                patch("apps.ai_lab.hybrid_agent.answer_hybrid", side_effect=clinical) as writer:
            services.answer(question, "luna", ["uptodate"], [], None)
        self.assertEqual(writer.call_count, 1)
        self.assertTrue(media.requested("الگوریتم درمانی را نشان بده"))

    def test_mixed_request_keeps_clinical_answer_and_openable_article(self):
        plan = {"requests": [{"kind": "article", "query": "Hypertension in adults"}],
                "clinical_question": "پایش فشار خون در بزرگسالان چگونه است؟"}
        with patch.object(lookup, "chat", return_value=(plan, {})), patch("apps.ai_lab.hybrid_agent.answer_hybrid",
                return_value={"parts": [{"status": "not_found", "items": []}], "stages": [], "warnings": []}) as writer:
            clinical, resources = services.answer("مقاله فشارخون را بده و پایش آن را توضیح بده", "luna",
                                                  ["uptodate"], [], None)["parts"]
        self.assertEqual(writer.call_args.args[0], plan["clinical_question"])
        self.assertEqual(resources["items"][0]["resource_kind"], "article")
        self.assertNotIn("result_type", clinical)


class RoutingTests(SimpleTestCase):
    def test_formats_and_source_nouns(self):
        for query in ("گاید لاین برای X", "مقالهٔ X", "الگوریتم درمانی X", "جدول X", "عکس X",
                      "تصاویر X", "جداول X", "درخت تصمیم X", "show the flowchart", "معرفی راهنمای بالینی X"):
            with self.subTest(query=query):
                self.assertTrue(lookup.candidate(query))
        for query in ("دوز دارو چقدر است؟", "درمان‌ها را به شکل جدول بنویس", "compare A and B in a table"):
            with self.subTest(query=query):
                self.assertFalse(lookup.candidate(query))

    def test_selector_cannot_create_targets_or_borrow_an_id_from_another_request(self):
        item = lookup.documents("article", [{"id": "1", "title": "A"}])[0]
        with patch.object(lookup, "chat", return_value=({"matches": [[], ["0"]]}, {})), self.assertRaises(ProviderError):
            lookup.selected([[item], []], [{"kind": "article", "query": "X"}, {"kind": "guideline"}], "luna", [])
