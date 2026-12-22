"""Focused tests for Phase 1: flexible matching, Persian typo/prefix handling,
article-first top-16 ranking and full hierarchical section subtree scoping."""
from io import StringIO
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from apps.ai_lab import lexical, question_profile as profiles, test_reference_index as fixtures
from apps.ai_lab.models import ReferenceArticle, ReferenceParagraph, ReferenceSection
from apps.ai_lab.retrieval import Passage
from apps.uptodate import search_concepts as sc
from . import evidence, hierarchy, regimens
from .models import RetrievalGeneration
from .retrieval import HybridRetriever


class Phase1MatchingTests(SimpleTestCase):
    def test_shortlist_default_is_16_articles(self):
        self.assertEqual(settings.AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES, 16)

    def test_condition_matches_is_order_independent_and_guards_subtypes(self):
        self.assertTrue(regimens.condition_matches("type 2 diabetes", "Diabetes mellitus, type 2:"))
        self.assertTrue(regimens.condition_matches("type 2 diabetes", "Diabetes mellitus (type 2):"))
        self.assertTrue(regimens.condition_matches("type 2 diabetes", "Pregestational diabetes mellitus:"))
        self.assertTrue(regimens.condition_matches("type 2 diabetes", "Diabetes in pregnancy:"))
        self.assertTrue(regimens.condition_matches("diabetic nephropathy", "Nephropathy, diabetic:"))
        # Conflicting subtypes must NOT match.
        self.assertFalse(regimens.condition_matches("type 2 diabetes", "Diabetes mellitus, type 1:"))
        self.assertFalse(regimens.condition_matches("diabetes mellitus", "Diabetes insipidus:"))
        self.assertFalse(regimens.condition_matches("community-acquired pneumonia", "Hospital-acquired pneumonia:"))

    def test_drug_aliases_match_singular_and_plural_monograph_titles(self):
        self.assertTrue(regimens.drug_name_matches("insulins", ["insulin"]))
        self.assertTrue(regimens.drug_name_matches("insulin", ["insulins"]))
        self.assertTrue(regimens.drug_name_matches("statins", ["statin"]))
        self.assertFalse(regimens.drug_name_matches("metformin", ["insulin"]))

    def test_regimen_roles_matches_insulins_monograph_and_reordered_type2_label(self):
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy", "dose"],
            "focus": "insulin dosing in type 2 diabetes",
            "regimen_requested": True,
            "conditions": [{"name": "type 2 diabetes", "status": "reported"}],
            "medications": ["insulin"],
            "constraints": [],
        })
        passage = Passage(
            "P101", "999", "Insulins: Drug information", "Dosing: Adult",
            "Subcutaneous: 0.5 units/kg daily divided.",
            {"screen": "uptodateArticle", "params": {"id": "999", "sectionId": "S1"}},
            "a" * 64,
            heading_path=("Dosing: Adult",),
            context=({"quote": "Diabetes mellitus, type 2:", "source_anchor": "L1", "ordinal": 1},),
            ordinal=2,
        )
        roles = regimens.regimen_roles([passage], ["insulin"], profile, "type 2 diabetes insulin dose", "adult")
        self.assertIn("P101", roles)
        self.assertIn(("insulin", "amount"), roles["P101"])
        self.assertIn(("insulin", "route"), roles["P101"])

    def test_primary_management_article_outranks_shorter_dka_and_patient_handout(self):
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "diabetes pharmacotherapy in pregnancy",
            "regimen_requested": True,
            "conditions": [{"name": "type 2 diabetes", "status": "reported"}],
            "constraints": ["pregnancy"],
        })
        context = lexical.search_context(
            "diabetes mellitus type 2 pregnancy pharmacotherapy",
            ["type 2 diabetes pregnancy pharmacotherapy"],
            intent="drug_therapy", question_profile=profile,
        )
        primary = SimpleNamespace(
            source_id="100",
            title="Preexisting (pregestational) diabetes mellitus: Obstetric issues and pregnancy management",
        )
        dka = SimpleNamespace(source_id="200", title="Diabetic ketoacidosis in pregnancy")
        handout = SimpleNamespace(
            source_id="300",
            title="Patient education: Care during pregnancy for patients with type 1 or 2 diabetes (Beyond the Basics)",
        )
        ranked = hierarchy.rank_articles(
            [dka, handout, primary], "type 2 diabetes pregnancy pharmacotherapy",
            context=context, profile=profile, intent="drug_therapy", limit=16,
        )
        self.assertEqual([a.source_id for a in ranked], ["100", "200", "300"])

        # context_article_ids must exclude unrequested DKA and patient education.
        passages = [
            Passage("P1", "100", primary.title, "Pharmacotherapy", "Insulin is preferred.", {}, "a" * 64),
            Passage("P2", "200", dka.title, "Summary", "DKA target 100 to 150 mg/dL.", {}, "b" * 64),
            Passage("P3", "300", handout.title, "General", "Talk to your doctor.", {}, "c" * 64),
        ]
        self.assertEqual(
            evidence.context_article_ids(passages, profile, query="type 2 diabetes pregnancy", intent="drug_therapy"),
            {"100"},
        )

    def test_persian_transposition_and_incomplete_prefix_repair_unknown_words_safely(self):
        lex = sc.ConceptLexicon(
            concepts={
                "met": sc.Concept("met", "drug", 500, "metformin"),
                "h1": sc.Concept("h1", "condition", 100, "hypoplasia"),
                "h2": sc.Concept("h2", "condition", 100, "hypoparathyroidism"),
            },
            forms={
                "بارداری": (sc.Entry("context:pregnancy", "context", source="terms"),),
                "متفورمین": (sc.Entry("c:met", "subject", "drug", "drugs_fa"),),
                "هیپوپلازی": (sc.Entry("c:h1", "subject", "condition", "concepts_fa"),),
                "هیپوپاراتیروئیدی": (sc.Entry("c:h2", "subject", "condition", "concepts_fa"),),
            },
            translit={},
        )
        lex.translit_threshold = 0.8
        lex.translit_conditions = {}
        # Adjacent swap on an unknown Persian word -> repaired and flagged confirm=True.
        tag_typo = lex.tag("باردرای")
        self.assertIn("context:pregnancy", tag_typo.keys("context"))
        self.assertEqual(tag_typo.respelled, (("باردرای", "بارداری"),))
        # Incomplete unique prefix -> repaired and flagged confirm=True.
        tag_prefix = lex.tag("متفورم")
        self.assertIn("c:met", tag_prefix.concepts())
        self.assertEqual(tag_prefix.respelled, (("متفورم", "متفورمین"),))
        # Ambiguous prefix is NOT guessed.
        tag_ambig = lex.tag("هیپوپ")
        self.assertEqual(tag_ambig.respelled, ())
        # Known word is never altered.
        tag_known = lex.tag("هیپوپلازی")
        self.assertEqual(tag_known.respelled, ())
        self.assertEqual(tag_known.concepts(), ["c:h1"])


class Phase1HierarchyIntegrationTests(TestCase):
    databases = "__all__"
    setUp_source = fixtures.ReferenceIndexTests.setUp
    write_article = fixtures.ReferenceIndexTests.write_article
    add_title = fixtures.ReferenceIndexTests.add_title
    build_reference = fixtures.ReferenceIndexTests.build

    def setUp(self):
        self.setUp_source()
        # Build a deep multi-level pregnancy-diabetes article (>12 paragraphs in Pharmacotherapy)
        # plus a shorter DKA distractor article.
        deep_paragraphs = [
            f'<p>Overview paragraph {i}: glucose monitoring and general insulin resistance considerations in pregnancy.</p>'
            for i in range(1, 13)
        ]
        html = (
            '<div id="topicText">'
            '<p class="headingAnchor" id="H1"><span class="h1">Introduction</span></p>'
            '<p>Diabetes mellitus complicates many pregnancies worldwide with historical background.</p>'
            '<p class="headingAnchor" id="H2"><span class="h1">Pharmacotherapy</span></p>'
            + "".join(deep_paragraphs)
            + '<p class="headingAnchor" id="H3"><span class="h2">Insulin therapy</span></p>'
            '<p>Insulin is the preferred pharmacotherapy in pregestational diabetes mellitus during pregnancy.</p>'
            '<p class="headingAnchor" id="H4"><span class="h3">Dosing and titration</span></p>'
            '<p>Initial total daily insulin dose in pregnancy is 0.7 to 1.0 units/kg per day subcutaneously, '
            'divided between basal and prandial insulin with close titration after week 18.</p>'
            '<p class="headingAnchor" id="H5"><span class="h1">References</span></p>'
            '<p>Citation list unrelated to dosing recommendations.</p>'
            '</div>'
        )
        self.write_article(
            "3851", html,
            title="Preexisting (pregestational) diabetes mellitus: Obstetric issues and pregnancy management",
        )
        self.add_title("3852")
        self.write_article(
            "3852",
            fixtures.html("Summary", "Diabetic ketoacidosis in pregnancy target glucose is 100 to 150 mg/dL."),
            title="Diabetic ketoacidosis in pregnancy",
        )
        self.build_reference()
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        self.request = SimpleNamespace(user=SimpleNamespace(pk="phase1", is_authenticated=True, is_staff=True))

    def test_full_winning_section_subtree_is_scoped_without_first_8_ordinal_cut(self):
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy", "dose"],
            "focus": "insulin dosing in diabetes during pregnancy",
            "regimen_requested": True,
            "conditions": [{"name": "type 2 diabetes", "status": "reported"}],
            "constraints": ["pregnancy"],
        })
        retriever = HybridRetriever(self.request, generation=self.generation)
        with patch("apps.ai_retrieval.source_context.expand", side_effect=lambda r, s, *a, **kw: (s, {"enabled": False})):
            passages, audit = retriever.search(
                "type 2 diabetes pregnancy pharmacotherapy insulin dosing",
                question="دارودرمانی زنان دیابتی نوع دو در بارداری چیست؟",
                intent="drug_therapy",
                question_profile=profile,
            )
        self.assertTrue(audit["hierarchy"]["enabled"])
        self.assertEqual(audit["hierarchy"]["selected"][0]["article_id"], "3851")
        joined = " ".join(p.text for p in passages)
        # The deep sub-subsection paragraph (well past the old 8-chunk cap!) MUST survive.
        self.assertIn("0.7 to 1.0 units/kg per day", joined)
        # Background sections must NOT be pulled by the hierarchy scoper.
        selected_paths = " ".join(" > ".join(item["path"]) for item in audit["hierarchy"]["selected"]).lower()
        self.assertNotIn("introduction", selected_paths)
        self.assertNotIn("references", selected_paths)
