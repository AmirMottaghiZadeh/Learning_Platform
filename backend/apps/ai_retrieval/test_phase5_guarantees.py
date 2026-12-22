"""Focused tests for Phase 5: multi-condition round-robin, modifier condition
fairness, background/cross-reference demotion, minimal per-drug dose guarantee,
relative similarity threshold, and exclusion of patient/pediatric handouts."""
from io import StringIO
from types import SimpleNamespace

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings

from apps.ai_lab import hybrid_agent, lexical, question_profile as profiles
from apps.ai_lab import test_reference_index as fixtures
from apps.ai_lab.models import ReferenceArticle
from apps.ai_lab.retrieval import Passage
from . import evidence, hierarchy
from .models import RetrievalGeneration


def _p(num, text, *, article="10", title="Reference", heading="Treatment", path=None):
    hp = tuple(path) if path is not None else (heading,)
    return Passage(
        f"P{num}", article, title, heading, text,
        {"screen": "uptodateArticle", "params": {"id": article, "sectionId": heading, "searchAnchor": f"a{num}"}},
        "a" * 64, heading_path=hp, ordinal=num,
    )


class Phase5BehavioralTests(SimpleTestCase):
    def test_round_robin_prevents_one_high_cosine_article_from_starving_second_condition(self):
        # Hypertension article has 3 high-cosine chunks; Diabetes article has 2 lower ones.
        h1 = _p(1, "HTN detail 1.", article="3829", title="Hypertension management")
        h2 = _p(2, "HTN detail 2.", article="3829", title="Hypertension management")
        h3 = _p(3, "HTN detail 3.", article="3829", title="Hypertension management")
        d1 = _p(4, "Diabetes detail 1.", article="1801", title="Type 2 diabetes mellitus treatment")
        d2 = _p(5, "Diabetes detail 2.", article="1801", title="Type 2 diabetes mellitus treatment")
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "treatment of type 2 diabetes and hypertension",
            "regimen_requested": True,
            "conditions": [
                {"name": "type 2 diabetes", "status": "reported"},
                {"name": "hypertension", "status": "reported"},
            ],
        })
        scores = {"P1": 0.92, "P2": 0.90, "P3": 0.88, "P4": 0.75, "P5": 0.72}
        ordered = hybrid_agent.ordered_evidence(
            [h1, h2, h3, d1, d2], "type 2 diabetes hypertension treatment",
            ["treatment_selection"], question_profile=profile, vector_scores=scores,
        )
        # First 2 slots MUST include BOTH primary (diabetes) and modifier (hypertension)!
        first_two_articles = {p.article_id for p in ordered[:2]}
        self.assertEqual(first_two_articles, {"1801", "3829"})
        # Third/fourth continue round-robin instead of dumping all HTN first.
        self.assertEqual({p.article_id for p in ordered[:4]}, {"1801", "3829"})

    def test_background_and_cross_reference_passages_are_demoted_below_clinical_content(self):
        intro = _p(1, "Overview introduction to diabetes.", heading="Introduction", path=("Introduction",))
        xref = _p(2, 'See "Management of diabetes in pregnancy".', heading="Pharmacotherapy")
        body = _p(3, "Insulin is preferred with titration.", heading="Pharmacotherapy")
        ordered = hybrid_agent.ordered_evidence(
            [intro, xref, body], "diabetes pregnancy insulin",
            ["treatment_selection"],
            vector_scores={"P1": 0.95, "P2": 0.92, "P3": 0.60},
        )
        self.assertEqual([p.id for p in ordered], ["P3", "P1", "P2"])

    def test_minimal_dose_guarantee_places_best_amount_row_per_drug_first(self):
        bg_high = _p(1, "General discussion of glycemic monitoring.", article="10", title="Diabetes", heading="Monitoring")
        ins_dose = _p(2, "Subcutaneous: 0.7 to 1.0 units/kg/day divided.", article="20", title="Insulins: Drug information", heading="Dosing")
        met_dose = _p(3, "Oral: 500 mg twice daily.", article="30", title="Metformin: Drug information", heading="Dosing")
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy", "dose"],
            "focus": "insulin and metformin dosing in diabetes",
            "regimen_requested": True,
            "conditions": [{"name": "type 2 diabetes", "status": "reported"}],
            "medications": ["insulin", "metformin"],
        })
        roles = {
            "P2": {("insulin", "amount"), ("insulin", "route")},
            "P3": {("metformin", "amount"), ("metformin", "route")},
        }
        ordered = hybrid_agent.ordered_evidence(
            [bg_high, ins_dose, met_dose], "diabetes dosing", ["drug_regimen"],
            question_profile=profile, regimen_roles=roles,
            vector_scores={"P1": 0.95, "P2": 0.55, "P3": 0.50},
        )
        self.assertEqual({p.id for p in ordered[:2]}, {"P2", "P3"})
        self.assertEqual(ordered[2].id, "P1")

    @override_settings(AI_LAB_HYBRID_MIN_SIMILARITY=0.25)
    def test_focus_passages_applies_relative_similarity_threshold(self):
        p_high = _p(1, "Preferred insulin regimen.", heading="Pharmacotherapy")
        p_mid = _p(2, "Close relevant titration note.", heading="Titration")
        p_low = _p(3, "Weak tangential mention.", heading="Other")
        # best_sim = 0.80 -> threshold = max(0.25, 0.80 * 0.7) = 0.56
        selected, audit = evidence.focus_passages(
            [p_high, p_mid, p_low], "دوز انسولین", "insulin dosing",
            intent="drug_therapy",
            vector_scores={"P1": 0.80, "P2": 0.60, "P3": 0.45},
        )
        self.assertAlmostEqual(audit["similarity_threshold"], 0.56, places=3)
        self.assertEqual([p.id for p in selected], ["P1", "P2"])


class Phase5SubtreeExclusionTests(TestCase):
    databases = "__all__"
    setUp_source = fixtures.ReferenceIndexTests.setUp
    write_article = fixtures.ReferenceIndexTests.write_article
    add_title = fixtures.ReferenceIndexTests.add_title
    build_reference = fixtures.ReferenceIndexTests.build

    def setUp(self):
        self.setUp_source()
        self.write_article(
            "3851",
            fixtures.html("Pharmacotherapy", "Type 2 diabetes in pregnancy: insulin is preferred pharmacotherapy."),
            title="Preexisting diabetes mellitus: Pregnancy management",
        )
        self.add_title("3852")
        self.write_article(
            "3852",
            fixtures.html("Pharmacotherapy", "Patient education diabetes pregnancy general handout text."),
            title="Patient education: Care during pregnancy for patients with type 1 or 2 diabetes (Beyond the Basics)",
        )
        self.add_title("3853")
        self.write_article(
            "3853",
            fixtures.html("Pharmacotherapy", "Pediatric type 2 diabetes pharmacotherapy management in children."),
            title="Management of type 2 diabetes mellitus in children and adolescents",
        )
        self.build_reference()
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")

    def test_select_section_subtrees_excludes_patient_education_and_pediatric_articles(self):
        articles = list(ReferenceArticle.objects.filter(
            generation_id=self.generation.source_generation,
            source_id__in=["3851", "3852", "3853"],
        ))
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "type 2 diabetes pharmacotherapy in pregnancy",
            "regimen_requested": True,
            "conditions": [{"name": "type 2 diabetes", "status": "reported"}],
            "constraints": ["pregnancy"],
        })
        context = lexical.search_context(
            "type 2 diabetes pregnancy pharmacotherapy",
            ["type 2 diabetes pregnancy pharmacotherapy"],
            intent="drug_therapy", question_profile=profile,
        )
        rows, audit = hierarchy.select_section_subtrees(
            self.generation.source_generation, articles, "type 2 diabetes pregnancy pharmacotherapy",
            context=context, profile=profile, audience="general", intent="drug_therapy",
        )
        article_ids = {row.article.source_id for row in rows}
        self.assertEqual(article_ids, {"3851"})
        self.assertNotIn("3852", article_ids)
        self.assertNotIn("3853", article_ids)
        self.assertEqual({item["article_id"] for item in audit["selected"]}, {"3851"})
