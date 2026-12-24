"""Focused tests for Phase 3: exact dose regex, unified context_words,
clinical drug-relevance ranking, comorbidity modifiers, question_profile fix,
and removal of rerank.py and structured_agent.py."""
from io import StringIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command
from django.test import SimpleTestCase, TestCase

from apps.ai_lab import hybrid_agent, lexical, question_profile as profiles
from apps.ai_lab import test_reference_index as fixtures
from apps.ai_lab.retrieval import Passage
from . import evidence, regimens
from .models import RetrievalGeneration
from .retrieval import HybridRetriever


class Phase3UnitTests(SimpleTestCase):
    def test_rerank_and_structured_agent_files_are_removed(self):
        root = Path(settings.BASE_DIR)
        self.assertFalse((root / "apps" / "ai_retrieval" / "rerank.py").exists())
        self.assertFalse((root / "apps" / "ai_retrieval" / "test_rerank.py").exists())
        self.assertFalse((root / "apps" / "ai_lab" / "structured_agent.py").exists())
        self.assertFalse((root / "apps" / "ai_lab" / "test_structured_agent.py").exists())
        # Phase B reintroduced a bounded LLM reranker under a new module/settings.
        self.assertTrue((root / "apps" / "ai_retrieval" / "reranker.py").exists())
        self.assertTrue(hasattr(settings, "AI_LAB_RERANK_ENABLED"))
        self.assertTrue(hasattr(settings, "AI_LAB_RERANK_CANDIDATES"))

    def test_dose_regex_distinguishes_real_doses_from_lab_targets_and_concentrations(self):
        # Lab values, glucose targets, renal thresholds, concentrations and % MUST be False.
        for non_dose in [
            "63 to 140 mg/dL",
            "100 to 150 mg/dL",
            "3.5 to 7.8 mmol/L",
            "eGFR < 30 mL/min/1.73 m2",
            "10 mg/mL solution",
            "100 units/mL vial",
            "hemoglobin 10 g/dL",
            "HbA1c < 6.0%",
            "time in range > 70%",
        ]:
            self.assertFalse(evidence.DOSE_NUMBER.search(non_dose), f"False positive for: {non_dose}")
            self.assertFalse(hybrid_agent.dose_line(non_dose), f"dose_line false positive for: {non_dose}")

        # Real drug doses MUST be True (including insulin units/kg/day and per day!).
        for real_dose in [
            "0.7 to 1.0 units/kg/day subcutaneously",
            "0.7 to 1.0 units/kg per day",
            "500 mg orally twice daily",
            "850 mg once daily",
            "2000 mg/day in divided doses",
            "10 mg IV every 6 hours",
            "2 units/hr IV infusion",
            "50 mg/m2 IV once",
        ]:
            self.assertTrue(evidence.DOSE_NUMBER.search(real_dose), f"Missed real dose: {real_dose}")
            self.assertTrue(hybrid_agent.dose_line(real_dose), f"dose_line missed: {real_dose}")

    def test_context_words_unifies_pregnancy_synonyms_in_regimens_and_lexical(self):
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy", "dose"],
            "focus": "insulin dosing in pregestational diabetes",
            "regimen_requested": True,
            "conditions": [{"name": "type 2 diabetes", "status": "reported"}],
            "medications": ["insulin"],
            "constraints": ["pregnancy"],
        })
        # Heading uses "pregestational" without the literal word "pregnancy".
        passage = Passage(
            "P20", "100", "Pregestational diabetes mellitus: Obstetric issues", "Insulin therapy",
            "Insulin is preferred; initial insulin dose is 0.7 units/kg per day subcutaneously.",
            {"screen": "uptodateArticle", "params": {"id": "100", "sectionId": "S1"}},
            "a" * 64, heading_path=("Pharmacotherapy", "Insulin therapy"),
        )
        roles = regimens.regimen_roles([passage], ["insulin"], profile, "type 2 diabetes", "general")
        self.assertIn("P20", roles)
        self.assertIn(("insulin", "amount"), roles["P20"])
        self.assertEqual(
            hybrid_agent.missing_facets([passage], profile, "type 2 diabetes", drugs=["insulin"]),
            [],
        )
        # therapy_title_fit uses context_words too (pregestational <-> pregnancy).
        ctx = lexical.search_context(
            "diabetes pregnancy", ["diabetes pregnancy"], intent="drug_therapy", question_profile=profile
        )
        self.assertGreater(
            lexical.therapy_title_fit("Pregestational type 2 diabetes management", ctx),
            0.0,
        )

    def test_dose_required_does_not_turn_false_for_multiple_conditions(self):
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "pharmacotherapy for type 2 diabetes and hyperlipidemia in pregnancy",
            "regimen_requested": True,
            "conditions": [
                {"name": "type 2 diabetes", "status": "reported"},
                {"name": "hyperlipidemia", "status": "reported"},
            ],
            "constraints": ["pregnancy"],
        })
        # Old bug returned False when len(conditions) >= 2 without the word "دوز".
        self.assertTrue(
            profiles.dose_required(
                profile,
                question="در زنان باردار و مبتلا به دیابت نوع دوم که چربی خون بالایی دارند دارودرمانی مناسب چیست؟",
            )
        )

    def test_comorbid_conditions_are_modifiers_not_joint_overrides(self):
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "type 2 diabetes and hyperlipidemia in pregnancy",
            "regimen_requested": True,
            "conditions": [
                {"name": "type 2 diabetes", "status": "reported"},
                {"name": "hyperlipidemia", "status": "reported"},
            ],
            "constraints": ["pregnancy"],
        })
        primary, modifiers = profiles.primary_and_modifier_conditions(profile)
        self.assertEqual(primary, ["type 2 diabetes"])
        self.assertEqual(modifiers, ["hyperlipidemia"])
        self.assertEqual(evidence.joint_condition_stems(profile), [])
        self.assertEqual(evidence.modifier_condition_stems(profile), [frozenset({"hyperlipidemia"})])

    def test_answer_hybrid_routes_directly_to_hybrid_agent_without_structured_agent(self):
        p = Passage("P1", "10", "Pregestational diabetes", "Pharmacotherapy",
                    "Insulin 0.7 units/kg/day subcutaneously is preferred in pregnancy.",
                    {"screen": "uptodateArticle", "params": {"id": "10", "sectionId": "S1", "searchAnchor": "a1"}},
                    "a" * 64, heading_path=("Pharmacotherapy",))
        retriever = SimpleNamespace(
            generation=SimpleNamespace(pk="gen1", embedding_ready=True),
            check_cancelled=lambda: None,
            article_candidates=lambda q, limit=16: [{"id": "10", "title": "Pregestational diabetes"}],
            validate=lambda fresh=False: None,
        )
        retriever.search = lambda query, **kwargs: ([p], {
            "engine": "hybrid", "score_mode": "cosine",
            "vector_scores": {"P1": 0.91},
            "semantic_queries": kwargs.get("semantic_queries"),
        })
        plan_reply = {
            "role": "assistant", "content": None,
            "tool_calls": [{"id": "call_1", "type": "function", "function": {
                "name": "search_references",
                "arguments": (
                    '{"query":"type 2 diabetes pregnancy pharmacotherapy","lookup_kind":"topic",'
                    '"audience":"general","intent":"drug_therapy","question_profile":'
                    '{"kind":"disease_question","objectives":["drug_therapy"],"focus":"diabetes in pregnancy",'
                    '"regimen_requested":true,"conditions":[{"name":"type 2 diabetes","status":"reported"}],'
                    '"constraints":["pregnancy"]}}'
                ),
            }}],
        }
        writer_reply = {"role": "assistant", "content": "انسولین با دوز ۰٫۷ واحد/کیلوگرم/روز زیرجلدی ترجیح دارد. [P1]"}
        with patch.object(hybrid_agent, "stream_chat", side_effect=[(plan_reply, {}), (writer_reply, {})]):
            result = hybrid_agent.answer_hybrid(
                "دارودرمانی دیابت در بارداری چیست؟", [], None, retriever=retriever,
            )
        part = result["parts"][0]
        self.assertEqual(part["retrieval"]["engine"], "hybrid_agent")
        self.assertEqual(part["status"], "answered")
        self.assertEqual(part["retrieval"]["searches"][0]["score_mode"], "cosine")
        self.assertTrue(part["retrieval"]["searches"][0]["semantic_queries"])


class Phase3DrugCompletionTests(TestCase):
    databases = "__all__"
    setUp_source = fixtures.ReferenceIndexTests.setUp
    write_article = fixtures.ReferenceIndexTests.write_article
    add_title = fixtures.ReferenceIndexTests.add_title
    build_reference = fixtures.ReferenceIndexTests.build

    def setUp(self):
        from .retrieval import drug_name_catalog
        drug_name_catalog.cache_clear()
        self.setUp_source()
        self.add_title("100")
        self.write_article(
            "100",
            fixtures.html("Pharmacotherapy", "For diabetes in pregnancy we recommend insulin; glucose target is 63 to 140 mg/dL. Note folate supplementation; folate folate folate."),
            title="Pregestational diabetes mellitus",
        )
        self.add_title("200")
        self.write_article(
            "200",
            fixtures.html("Dosing: Adult", "Diabetes mellitus, type 2: Subcutaneous: 0.7 units/kg/day divided."),
            title="Insulins: Drug information",
        )
        self.add_title("300")
        self.write_article(
            "300",
            fixtures.html("Dosing: Adult", "Pregnancy prophylaxis: Oral: 400 mcg daily."),
            title="Folic acid: Drug information",
        )
        self.build_reference()
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        self.request = SimpleNamespace(user=SimpleNamespace(pk="phase3", is_authenticated=True, is_staff=True))

    def test_complete_mentioned_drugs_prefers_clinical_relevance_and_ignores_mg_dl_as_dose(self):
        # Passage mentions "folic acid" repeatedly in filler, while "insulin" is
        # recommended once with "63 to 140 mg/dL" (NOT a dose!).
        p1 = Passage(
            "P9001", "100", "Pregestational diabetes mellitus", "Pharmacotherapy",
            "We recommend insulin in pregnancy with target glucose 63 to 140 mg/dL.",
            {"screen": "uptodateArticle", "params": {"id": "100", "sectionId": "S1"}},
            "a" * 64, heading_path=("Pharmacotherapy",),
        )
        p2 = Passage(
            "P9002", "100", "Pregestational diabetes mellitus", "Notes",
            "Folic acid is mentioned here. Folic acid again.",
            {"screen": "uptodateArticle", "params": {"id": "100", "sectionId": "S2"}},
            "a" * 64, heading_path=("Notes",),
        )
        p3 = Passage(
            "P9003", "100", "Pregestational diabetes mellitus", "Notes",
            "Another mention of folic acid in routine prenatal notes.",
            {"screen": "uptodateArticle", "params": {"id": "100", "sectionId": "S2"}},
            "a" * 64, heading_path=("Notes",),
        )
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy", "dose"],
            "focus": "insulin dosing in pregnancy",
            "regimen_requested": True,
            "conditions": [{"name": "type 2 diabetes", "status": "reported"}],
            "constraints": ["pregnancy"],
        })
        retriever = HybridRetriever(self.request, generation=self.generation)
        with patch("django.conf.settings.AI_LAB_DRUG_FACT_MAX_DRUGS", 1):
            _result, audit = retriever.complete_mentioned_drugs(
                [p1, p2, p3],
                question="دارودرمانی دیابت در بارداری",
                query="type 2 diabetes pregnancy pharmacotherapy",
                intent="drug_therapy",
                question_profile=profile,
                vector_scores={"P9001": 0.90, "P9002": 0.25, "P9003": 0.20},
            )
        # Insulin MUST be chosen over more-frequently-repeated folic acid, AND
        # "63 to 140 mg/dL" must NOT trick has_evidence("insulin") into skipping it!
        self.assertEqual(audit["drugs"], ["insulin"])
        self.assertNotIn("insulin", audit["covered"])
