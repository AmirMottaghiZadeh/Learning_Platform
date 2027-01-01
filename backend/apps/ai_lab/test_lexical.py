from unittest.mock import patch

from django.db import connection
from django.test import SimpleTestCase, TestCase, override_settings
from django.test.utils import CaptureQueriesContext

from . import lexical, reference_index, test_reference_index as fixtures
from .passages import Passage
from .provider import ProviderError


class LexicalRankingTests(SimpleTestCase):
    def test_detects_first_line_with_or_without_an_explicit_regimen(self):
        for question in ["خط اول درمان چیست؟", "درمان خط اول بیماری", "داروی خط اول چیست؟",
                         "خط‌اول‌درمان چیست", "درمان اولیه چیست؟", "first-line treatment", "first line therapy",
                         "آرتریت روماتویید درمان خط اولش چیه",
                         "دارودرمانی اولیهٔ افسردگی اساسی", "دارودرمانی اولیه افسردگی اساسی",
                         "دارودرمانی خط اول افسردگی", "درمان دارویی اولیه افسردگی"]:
            with self.subTest(question=question):
                context = lexical.search_context(question, ["example condition"])
                self.assertTrue(context.first_line_regimen)
                self.assertIn("treatment", context.intents)
                self.assertIn("dosing", context.terms)
                self.assertTrue(lexical.first_line_without_regimen(question))
        self.assertFalse(lexical.treatment_selection_without_regimen("دارو و دوز خط اول درمان چیست؟"))
        for question in ["خط دوم درمان چیست؟", "درمان نگهدارنده چیست؟", "دارودرمانی خط دوم افسردگی",
                         "درمان مقاوم به دارو", "second-line therapy", "maintenance treatment"]:
            with self.subTest(question=question):
                self.assertTrue(lexical.later_line_treatment(question))
                self.assertTrue(lexical.therapy_question(question))
                self.assertIn("treatment", lexical.search_context(question, ["example condition"]).intents)
        # Later-line/maintenance wording without a dosing word is a selection
        # question too; explicit dosing still keeps the regimen requirement.
        self.assertTrue(lexical.treatment_selection_without_regimen("دارودرمانی خط دوم افسردگی"))
        self.assertFalse(lexical.treatment_selection_without_regimen("دارو و دوز خط دوم درمان چیست؟"))
        # Adverse-effect questions remain unrelated to first-line selection.
        self.assertFalse(lexical.first_line_treatment("عوارض دارو چیست؟"))
        self.assertFalse(lexical.therapy_question("عوارض دارو چیست؟"))

    def test_later_line_and_maintenance_sections_are_complementary_not_excluded(self):
        context = lexical.search_context("دارودرمانی اولیهٔ افسردگی اساسی", ["major depressive disorder"])
        self.assertTrue(context.first_line_preference)
        path = ["Treatment", "Second-line therapy"]
        self.assertGreaterEqual(lexical.initial_match(path, "Example agent after initial failure."), 0)
        neutral = lexical.heading_score("Overview of care", ["Treatment", "Overview of care"], context)
        self.assertGreaterEqual(lexical.heading_score("Second-line therapy", path, context), neutral)
        self.assertGreaterEqual(lexical.heading_score("Maintenance therapy", ["Treatment", "Maintenance therapy"], context), 0)

    def test_first_line_ranks_administration_and_dose_evidence_without_changing_the_question(self):
        context = lexical.search_context("خط اول درمان بیماری و دوز آن چیست؟", ["example condition"])
        self.assertGreater(lexical.heading_score("Administration", [], context),
                           lexical.heading_score("Epidemiology", [], context))
        self.assertGreater(lexical.text_score("Example agent: 5 mg orally once daily, with source restrictions.", context),
                           lexical.text_score("Historical background for the example condition.", context))

    def context(self, question="عوارض داروی آریپیپرازول", **kwargs):
        return lexical.search_context(question, ["aripiprazole"], lookup_kind="drug", **kwargs)

    def test_intent_inference_and_terms_are_bounded_not_a_clinical_answer(self):
        context = self.context(keywords=["akathisia " * 100] * 40)
        self.assertIn("adverse_effects", context.intents)
        self.assertIn("aripiprazole", context.terms)
        self.assertLessEqual(len(context.terms), lexical.MAX_TERMS)
        self.assertTrue(all(len(term) <= 40 for term in context.terms))
        self.assertIn("renal_dose", self.context("تنظیم دوز در نارسایی کلیوی").intents)

    def test_topic_treatment_rank_preserves_tag_only_candidates_and_stable_ties(self):
        articles = [{"id": "1", "title": "Psoriasis: Epidemiology"},
                    {"id": "2", "title": "Psoriasis in children: Treatment"},
                    {"id": "3", "title": "Management of psoriasis in adults"},
                    {"id": "4", "title": "A tagged topic without query words"},
                    {"id": "5", "title": "A tagged topic without query words"}]
        context = lexical.search_context("درمان پسوریازیس بزرگسالان", ["psoriasis"], audience="adult")
        ranked = lexical.rank_topics(articles, context)
        self.assertEqual(ranked[0]["id"], "3")
        self.assertEqual({row["id"] for row in ranked}, {row["id"] for row in articles})
        self.assertLess([row["id"] for row in ranked].index("4"), [row["id"] for row in ranked].index("5"))
        self.assertEqual(articles[0]["id"], "1")

    def test_monograph_and_requested_population_priorities_dominate_keyword_overlap(self):
        articles = [{"id": "a", "title": "Aripiprazole treatment adverse reactions in adults"},
                    {"id": "b", "title": "Aripiprazole: Patient drug information"},
                    {"id": "c", "title": "Aripiprazole: Pediatric drug information"},
                    {"id": "d", "title": "Aripiprazole: Drug information"}]
        self.assertEqual(lexical.rank_topics(articles, self.context())[0]["id"], "d")
        self.assertEqual(lexical.rank_topics(articles, self.context(audience="pediatric"))[0]["id"], "c")
        self.assertEqual(lexical.rank_topics(articles, self.context(audience="patient"))[0]["id"], "b")

    def test_clinical_terms_share_common_synonyms_and_abbreviations(self):
        self.assertIn("hypertens", lexical.clinical_terms("high blood pressure"))
        self.assertTrue(lexical.clinical_terms("BP") & lexical.clinical_terms("hypertension"))
        self.assertIn("intracerebral", lexical.clinical_terms("ICH"))
        self.assertTrue(lexical.clinical_terms("kidney disease") & lexical.clinical_terms("renal impairment"))

    def test_broad_treatment_prefers_overview_but_explicit_scope_keeps_specific_article(self):
        articles = [{"id": "specific", "title": "Plaque psoriasis in adults: Treatment with topical therapy"},
                    {"id": "overview", "title": "Plaque psoriasis in adults: Overview of management"}]
        context = lexical.search_context("خط اول درمان پسوریازیس چیست", ["plaque psoriasis"],
                                         audience="adult", keywords=["first-line treatment"])
        self.assertTrue(context.broad_treatment)
        self.assertEqual(lexical.rank_topics(articles, context)[0]["id"], "overview")
        context = lexical.search_context("درمان موضعی پسوریازیس چیست", ["plaque psoriasis"],
                                         audience="adult", keywords=["topical therapy"])
        self.assertFalse(context.broad_treatment)
        self.assertEqual(lexical.rank_topics(articles, context)[0]["id"], "specific")

    def test_parent_heading_promotes_specific_children_without_guessing_answer(self):
        context = self.context()
        self.assertGreater(lexical.heading_score("Akathisia", ["Adverse Reactions", "Akathisia"], context),
                           lexical.heading_score("Pharmacokinetics", ["Pharmacokinetics"], context))

    def test_explicit_aspect_outranks_incidental_treatment_word(self):
        context = lexical.search_context("پس از درمان اچ پیلوری چگونه ریشه کنی تایید می‌شود؟", ["h pylori"],
                                         keywords=["confirmation", "eradication", "test of cure"])
        self.assertGreater(lexical.heading_score("CONFIRMATION OF ERADICATION (TEST OF CURE)", [], context),
                           lexical.heading_score("Treatment", [], context))

    def test_broad_treatment_promotes_explicit_source_recommendation_over_repeated_keywords(self):
        context = lexical.search_context("خط اول درمان پسوریازیس چیست", ["psoriasis"], keywords=["first-line treatment"])
        background = "Background discussion of psoriasis, including the terminology first line. " * 30
        recommendation = "For patients with psoriasis, we suggest initial treatment subject to the original population restrictions."
        self.assertGreater(lexical.text_score(recommendation, context), lexical.text_score(background, context))

    def test_late_relevant_paragraph_becomes_first_without_changing_anchor_or_text(self):
        def passage(number, text):
            return Passage(f"P{number}", "1", "Aripiprazole", "Adverse Reactions", text,
                                     {"params": {"searchAnchor": f"original-{number}"}}, "hash")
        first = passage(1, "Unrelated opening background.")
        last = passage(90, "Aripiprazole adverse reactions: original qualifications and restrictions.")
        sections = [{"id": "T1", "heading": "Adverse Reactions", "passages": [first, last]}]
        result = lexical.rank_memory_sections(sections, self.context(), {})
        self.assertIs(result[0]["passages"][0], last)
        self.assertEqual(last.target["params"]["searchAnchor"], "original-90")
        self.assertIs(sections[0]["passages"][0], first)

    def test_budget_keeps_whole_paragraphs_and_covers_selected_sections(self):
        def passage(number):
            return Passage(f"P{number}", "1", "Title", "Heading", "x" * 5000, {}, "hash")
        sections = [{"id": "T1", "passages": [passage(n) for n in range(1, 30)]},
                    {"id": "T2", "passages": [passage(99)]}]
        audit = {}
        result = lexical.bounded_passages(sections, ["T1", "T2"], audit)
        self.assertEqual(result[1].id, "P99")
        self.assertLessEqual(sum(len(p.text) for p in result), lexical.MAX_PASSAGE_CHARACTERS)
        self.assertTrue(all(len(p.text) == 5000 for p in result))
        self.assertTrue(audit["limited"])
        self.assertLessEqual(len(result), lexical.MAX_RANKED_PASSAGES)

@override_settings(AI_LAB_PREPROCESSED_MODE="prefer")
class LexicalIndexTests(TestCase):
    # Reuse source-fixture helpers, not their test methods.
    setUp = fixtures.ReferenceIndexTests.setUp
    write_article = fixtures.ReferenceIndexTests.write_article
    add_title = fixtures.ReferenceIndexTests.add_title
    build = fixtures.ReferenceIndexTests.build

    def read_sections(self, article_ids, audit=None, *, context=None):
        audit = {} if audit is None else audit
        sections, passage_number = [], 0
        for identifier in article_ids:
            prepared = reference_index.read_sections(identifier, len(sections), passage_number, audit, context=context)
            if prepared is None:
                return None
            prepared_sections, eligible_count = prepared
            sections.extend(prepared_sections)
            passage_number += eligible_count
        return sections

    def context(self):
        return lexical.search_context("عارضه مهم آریپیپرازول", ["aripiprazole"], lookup_kind="drug")

    def test_first_line_keeps_late_numeric_regimen_with_original_anchor_in_prepared_and_fallback(self):
        # Synthetic evidence, not a clinical dosing recommendation.
        body = '<div id="topicText"><p class="headingAnchor" id="H1"><span class="h1">Summary and recommendations</span></p>'
        body += '<p>For this synthetic condition, we suggest initial treatment with the example agent, respecting all source restrictions.</p>'
        body += '<p class="headingAnchor" id="H2"><span class="h1">Administration</span></p>'
        body += ''.join(f'<p>Historical background paragraph {number} without medication details or a proposed regimen.</p>' for number in range(12))
        detail = 'Example agent: 5 mg orally once daily for the synthetic adult population only, with source restrictions.'
        body += '<p>' + detail + '</p></div>'
        self.write_article("3851", body)
        self.build()
        context = lexical.search_context("خط اول درمان بیماری چیست؟", ["synthetic condition"])
        indexed = self.read_sections(["3851"], {}, context=context)
        actual = next(p for section in indexed for p in section["passages"] if p.text == detail)
        self.assertEqual(actual.target["params"]["sectionId"], "H2")
        self.assertTrue(actual.target["params"]["searchAnchor"])

    def make_long_article(self):
        body = '<div id="topicText">' + ''.join(
            f'<p class="headingAnchor" id="H{n}"><span class="h1">Background {n}</span></p><p>{fixtures.TEXT}</p>'
            for n in range(65))
        body += '<p class="headingAnchor" id="H99"><span class="h1">Significant Adverse Reactions</span></p>'
        body += ''.join(f'<p>{fixtures.TEXT} Historical information number {n}.</p>' for n in range(20))
        body += '<p>Aripiprazole adverse reactions include the exact original details, restrictions, and qualifications.</p></div>'
        self.write_article("3851", body, title="Aripiprazole: Drug information")
        return body

    def test_index_retrieves_relevant_section_after_sixty_and_late_block_first(self):
        self.make_long_article()
        self.build()
        audit = {}
        with CaptureQueriesContext(connection) as queries:
            sections = self.read_sections(["3851"], audit, context=self.context())
        self.assertEqual(sections[0]["heading"], "Significant Adverse Reactions")
        self.assertEqual(sections[0]["id"], "T66")
        best = sections[0]["passages"][0]
        self.assertIn("Aripiprazole adverse reactions", best.text)
        self.assertEqual(best.target["params"]["sectionId"], "H99")
        self.assertTrue(best.target["params"]["searchAnchor"])
        self.assertLessEqual(len(sections), lexical.MAX_RANKED_SECTIONS)
        self.assertLessEqual(len(queries), 6)
        self.assertTrue(all(query["sql"].lstrip().upper().startswith("SELECT") for query in queries))
        if connection.vendor == "postgresql":
            self.assertEqual(audit["lexical_engine"], "postgresql_fts")
            self.assertTrue(any("@@" in query["sql"] for query in queries))

    def test_english_stemming_matches_variant_without_loading_all_paragraphs(self):
        self.write_article("3851", fixtures.html(text="The prescribed therapies include medications with original population restrictions and qualifications."))
        self.build()
        context = lexical.search_context("درمان", ["therapy"], keywords=["medication"])
        audit = {}
        result = self.read_sections(["3851"], audit, context=context)
        self.assertTrue(result)
        self.assertGreater(audit["lexical_hits"], 0)

    def test_excluded_blocks_never_become_fts_evidence(self):
        body = '<div id="topicText"><p class="headingAnchor" id="H1"><span class="h1">Adverse Reactions</span></p><p>'
        body += "Aripiprazole adverse reactions " * 250
        body += '</p><p class="headingAnchor" id="H2"><span class="h1">Warnings</span></p><p>' + fixtures.TEXT + '</p></div>'
        self.write_article("3851", body)
        self.build()
        sections = self.read_sections(["3851"], {}, context=self.context())
        self.assertTrue(all(len(p.text) <= 6000 for section in sections for p in section["passages"]))
        self.assertFalse(any("Aripiprazole" in p.text for section in sections for p in section["passages"]))

    def test_no_lexical_matches_preserves_opening_context(self):
        self.build()
        context = lexical.search_context("سوال", ["unmatchableword"])
        result = self.read_sections(["3851"], {}, context=context)
        self.assertEqual(result[0]["passages"][0].text, fixtures.TEXT)

    def test_stale_index_falls_back_and_require_mode_refuses_old_content(self):
        self.build()
        self.write_article("3851", fixtures.html(text=fixtures.TEXT + " A new source update."))
        audit = {}
        self.assertIsNone(self.read_sections(["3851"], audit, context=self.context()))
        self.assertEqual(audit["preprocessing_fallbacks"], 1)
        with override_settings(AI_LAB_PREPROCESSED_MODE="require"), self.assertRaises(ProviderError):
            self.read_sections(["3851"], {}, context=self.context())

    def test_multiple_articles_preserve_unique_section_and_paragraph_ids(self):
        self.make_long_article()
        self.add_title("3852")
        self.write_article("3852", fixtures.html(heading="Adverse Reactions", text=fixtures.TEXT))
        self.build()
        sections = self.read_sections(["3851", "3852"], {}, context=self.context())
        identifiers = [section["id"] for section in sections]
        self.assertEqual(len(identifiers), len(set(identifiers)))
        identifiers = [p.id for section in sections for p in section["passages"]]
        self.assertEqual(len(identifiers), len(set(identifiers)))
