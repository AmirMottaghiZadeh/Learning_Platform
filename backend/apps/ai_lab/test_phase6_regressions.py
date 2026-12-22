"""Phase 6 regression safety net on the active hierarchical vector pipeline."""
from dataclasses import replace
import json
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import uuid

from django.test import SimpleTestCase, override_settings

from apps.ai_retrieval import regimens
from apps.ai_retrieval.chunking import token_count
from apps.ai_retrieval.retrieval import Passage
from . import hybrid_agent as agent, question_profile


def _passage(
    pid,
    article_id,
    title,
    section,
    text,
    *,
    heading_path=None,
    context=(),
    relations=(),
    ordinal=0,
):
    return Passage(
        id=pid,
        article_id=article_id,
        title=title,
        section=section,
        text=text,
        target={
            "screen": "uptodateArticle",
            "params": {
                "id": article_id,
                "sectionId": "H1",
                "searchAnchor": "utd-" + "a" * 32,
                "searchContentHash": "b" * 64,
            },
        },
        content_hash="b" * 64,
        ordinal=ordinal,
        heading_path=heading_path if heading_path is not None else (section,),
        context=tuple(context),
        relations=tuple(relations),
    )


def _tool_call(query, **kwargs):
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": "call_1",
                "type": "function",
                "function": {
                    "name": "search_references",
                    "arguments": json.dumps({"query": query, **kwargs}),
                },
            }
        ],
    }


def _pregnancy_diabetes_profile(*, regimen_requested=True):
    return {
        "kind": "disease_question",
        "objectives": ["drug_therapy"],
        "focus": "pharmacotherapy",
        "regimen_requested": regimen_requested,
        "conditions": [{"name": "type 2 diabetes", "status": "reported"}],
        "medications": ["metformin", "insulin"],
        "findings": [],
        "constraints": ["pregnancy"],
        "care_setting": "outpatient",
    }


@override_settings(
    AI_LAB_HYBRID_MAX_SEARCH_ROUNDS=1,
    AI_LAB_HYBRID_CONTEXT_TOKENS=6000,
    AI_LAB_TAG_SCOPED_SEARCH=False,
)
class Phase6RegressionTests(SimpleTestCase):
    def test_agent_prompt_restores_hierarchical_structural_and_population_rules(self):
        prompt = agent.AGENT_PROMPT
        for required in (
            "**نتیجهٔ کلی:**",
            "**گزینه‌های دارویی:**",
            "**دوز و نحوه مصرف:**",
            "**ملاحظات و محدودیت‌ها:**",
            "condition-by-condition",
            "EVERY clinically distinct branch",
            "تمام، همه، فهرست، لیست",
            "Write every drug name consistently in Latin letters",
            "never insert bidi or control characters",
            "دوز بزرگسالان در مونوگراف",
            "A general adult dose and a separate pregnancy recommendation do not establish a pregnancy-specific dose.",
        ):
            with self.subTest(required=required):
                self.assertIn(required, prompt)
        self.assertNotIn("English generic drug names may appear in parentheses.", prompt)

    def test_recommended_drug_doses_survive_tight_writer_budget(self):
        filler = _passage(
            "P10",
            "100",
            "General diabetes management",
            "Overview",
            "Long general discussion of glucose targets and counseling. " * 20,
        )
        metformin_dose = _passage(
            "P11",
            "101",
            "Metformin: Drug information",
            "Dosing: Adult",
            "Type 2 diabetes in pregnancy: Oral: Initial: 500 mg once or twice daily with meals.",
            heading_path=("Dosing: Adult",),
        )
        insulin_dose = _passage(
            "P12",
            "102",
            "Antenatal glycemic management",
            "Insulin dosing",
            "Type 2 diabetes in pregnancy: Initial insulin 0.5 units/kg/day subcutaneously in divided doses.",
            heading_path=("Insulin pharmacotherapy", "Insulin dosing"),
        )
        profile = _pregnancy_diabetes_profile(regimen_requested=True)
        passages = [filler, metformin_dose, insulin_dose]
        roles = regimens.regimen_roles(
            passages,
            ["metformin", "insulin"],
            profile,
            "type 2 diabetes pregnancy treatment",
            "adult",
        )
        scores = {"P10": 0.95, "P11": 0.62, "P12": 0.60}
        ordered = agent.ordered_evidence(
            passages,
            "type 2 diabetes pregnancy treatment",
            ["treatment_selection", "drug_regimen"],
            question="دارودرمانی و دوز دیابت نوع ۲ در بارداری چیست؟",
            question_profile=profile,
            intent="drug_therapy",
            audience="adult",
            regimen_roles=roles,
            vector_scores=scores,
        )
        budget = token_count(
            json.dumps(
                agent._evidence_payload([replace(metformin_dose, id="P1"), replace(insulin_dose, id="P2")]),
                ensure_ascii=False,
            )
        ) + 20
        admitted = {}
        agent._admit_evidence(admitted, {}, ordered, token_budget=budget)
        admitted_texts = {p.text for p in admitted.values()}
        self.assertIn(metformin_dose.text, admitted_texts)
        self.assertIn(insulin_dose.text, admitted_texts)
        self.assertNotIn(filler.text, admitted_texts)

    def test_monograph_dose_row_precedes_higher_cosine_background(self):
        background = _passage(
            "P20",
            "200",
            "Metformin: Drug information",
            "Introduction",
            "Metformin is a biguanide antihyperglycemic agent used in diabetes management.",
            heading_path=("Introduction",),
        )
        dosing = _passage(
            "P21",
            "200",
            "Metformin: Drug information",
            "Dosing: Adult",
            "Type 2 diabetes: Oral: Initial: 500 mg once or twice daily; maximum 2550 mg/day.",
            heading_path=("Dosing: Adult",),
        )
        ordered = agent.ordered_evidence(
            [background, dosing],
            "metformin dose",
            ["drug_regimen"],
            vector_scores={"P20": 0.96, "P21": 0.65},
        )
        self.assertEqual([p.id for p in ordered], ["P21", "P20"])

    def test_general_adult_monograph_dose_requires_explicit_bridge_for_pregnancy(self):
        profile = _pregnancy_diabetes_profile(regimen_requested=True)
        parent_without_bridge = _passage(
            "P30",
            "300",
            "Pregestational diabetes mellitus: Pregnancy management",
            "Pharmacotherapy",
            "Metformin may be considered in selected pregnant patients with type 2 diabetes.",
        )
        adult_monograph = _passage(
            "P31",
            "301",
            "Metformin: Drug information",
            "Dosing: Adult",
            "Diabetes mellitus, type 2: Oral: Initial: 500 mg once or twice daily.",
            heading_path=("Dosing: Adult",),
            relations=({"kind": "monograph", "source_id": "P30"},),
        )
        roles_without_bridge = regimens.regimen_roles(
            [parent_without_bridge, adult_monograph],
            ["metformin"],
            profile,
            "type 2 diabetes pregnancy",
            "adult",
        )
        self.assertNotIn(("metformin", "amount"), roles_without_bridge.get("P31", set()))

        parent_with_bridge = replace(
            parent_without_bridge,
            text="Use metformin at the same dose as in nonpregnant adults for type 2 diabetes in pregnancy.",
        )
        roles_with_bridge = regimens.regimen_roles(
            [parent_with_bridge, adult_monograph],
            ["metformin"],
            profile,
            "type 2 diabetes pregnancy",
            "adult",
        )
        self.assertIn(("metformin", "amount"), roles_with_bridge.get("P31", set()))

    def test_comparative_differential_question_preserves_every_named_condition(self):
        cold_passages = [
            _passage(
                f"P4{i}",
                "401",
                "The common cold in adults: Diagnosis",
                "Clinical features",
                f"Common cold feature number {i} with nasal congestion and rhinorrhea.",
            )
            for i in range(4)
        ]
        sinusitis = _passage(
            "P50",
            "402",
            "Acute sinusitis and rhinosinusitis in adults",
            "Clinical manifestations",
            "Acute bacterial sinusitis presents with persistent symptoms over 10 days or double sickening.",
        )
        otitis = _passage(
            "P51",
            "403",
            "Acute otitis media in adults",
            "Diagnosis",
            "Acute otitis media is characterized by bulging tympanic membrane and acute otalgia.",
        )
        profile = {
            "kind": "comparison",
            "objectives": ["differential"],
            "focus": "differential diagnosis",
            "regimen_requested": False,
            "conditions": [
                {"name": "common cold", "status": "reported"},
                {"name": "acute sinusitis", "status": "reported"},
                {"name": "acute otitis media", "status": "reported"},
            ],
            "medications": [],
            "findings": [],
            "constraints": [],
            "care_setting": "outpatient",
        }
        scores = {
            "P40": 0.95,
            "P41": 0.94,
            "P42": 0.93,
            "P43": 0.92,
            "P50": 0.78,
            "P51": 0.76,
        }
        ordered = agent.ordered_evidence(
            [*cold_passages, sinusitis, otitis],
            "common cold acute sinusitis acute otitis media differential",
            ["comparison"],
            question="تفاوت سرماخوردگی، سینوزیت حاد و عفونت گوش میانی چیست؟",
            question_profile=profile,
            intent="differential",
            vector_scores=scores,
        )
        budget = token_count(
            json.dumps(
                agent._evidence_payload(
                    [replace(cold_passages[0], id="P1"), replace(sinusitis, id="P2"), replace(otitis, id="P3")]
                ),
                ensure_ascii=False,
            )
        ) + 25
        admitted = {}
        agent._admit_evidence(admitted, {}, ordered, token_budget=budget)
        titles = {p.title for p in admitted.values()}
        self.assertEqual(
            titles,
            {
                "The common cold in adults: Diagnosis",
                "Acute sinusitis and rhinosinusitis in adults",
                "Acute otitis media in adults",
            },
        )

    def test_streamed_answer_skips_post_stream_verification_call(self):
        retriever = MagicMock()
        retriever.generation = SimpleNamespace(pk=uuid.uuid4())
        retriever.article_candidates.return_value = []
        retriever.search.return_value = (
            [
                _passage(
                    "P60",
                    "600",
                    "Antenatal glycemic management",
                    "Pharmacotherapy",
                    "Insulin is the preferred pharmacotherapy for pregestational diabetes in pregnancy.",
                )
            ],
            {"engine": "hybrid", "vector_scores": {"P60": 0.88}},
        )
        replies = [
            _tool_call("diabetes pregnancy treatment", intent="drug_therapy"),
            {"role": "assistant", "content": "**نتیجهٔ کلی:** انسولین درمان ترجیحی است. [P1]"},
        ]
        with patch.object(agent, "stream_chat", side_effect=[(m, {"latency_ms": 1}) for m in replies]), \
                patch.object(agent, "chat") as verify:
            result = agent.answer_hybrid("درمان دیابت در بارداری چیست؟", [], None, retriever=retriever)
        verify.assert_not_called()
        self.assertEqual(
            result["parts"][0]["retrieval"]["verification"],
            {"enabled": False, "checked": 0, "unsupported": 0, "dropped": 0},
        )

    def test_answer_hybrid_wires_regimen_roles_and_semantic_queries_into_writer_payload(self):
        background = _passage(
            "P70",
            "700",
            "Metformin: Drug information",
            "Introduction",
            "Metformin lowers hepatic glucose production in type 2 diabetes mellitus.",
            heading_path=("Introduction",),
        )
        dose = _passage(
            "P71",
            "700",
            "Metformin: Drug information",
            "Dosing: Adult",
            "Type 2 diabetes in pregnancy: Oral: Initial: 500 mg once or twice daily with meals.",
            heading_path=("Dosing: Adult",),
        )
        retriever = MagicMock()
        retriever.generation = SimpleNamespace(pk=uuid.uuid4())
        retriever.article_candidates.return_value = []
        retriever.search.return_value = (
            [background, dose],
            {
                "engine": "hybrid",
                "vector_scores": {"P70": 0.96, "P71": 0.61},
                "source_context": {"regimen_drugs": ["metformin"]},
            },
        )
        profile = _pregnancy_diabetes_profile(regimen_requested=True)
        captured_messages = []
        replies = [
            _tool_call(
                "type 2 diabetes pregnancy metformin dose",
                intent="drug_therapy",
                audience="adult",
                question_profile=profile,
            ),
            {
                "role": "assistant",
                "content": "**نتیجهٔ کلی:** دوز آغازین metformin برابر ۵۰۰ میلی‌گرم است. [P1]",
            },
        ]

        def fake_stream(messages, **kwargs):
            captured_messages.append(json.loads(json.dumps(messages)))
            return replies.pop(0), {"latency_ms": 1}

        with patch.object(agent, "stream_chat", side_effect=fake_stream):
            result = agent.answer_hybrid(
                "دوز متفورمین در دیابت نوع ۲ در بارداری چیست؟",
                [],
                None,
                retriever=retriever,
            )

        self.assertTrue(retriever.search.call_args.kwargs.get("semantic_queries"))
        tool_message = next(m for m in captured_messages[-1] if m.get("role") == "tool")
        sources = json.loads(tool_message["content"])["sources"]
        self.assertEqual(sources[0]["id"], "P1")
        self.assertIn("500 mg", sources[0]["text"])
        self.assertEqual(result["parts"][0]["items"][0]["quote"], dose.text)

    def test_multi_condition_treatment_question_still_requires_dose(self):
        profile = {
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "pharmacotherapy",
            "regimen_requested": True,
            "conditions": [
                {"name": "type 2 diabetes", "status": "reported"},
                {"name": "hyperlipidemia", "status": "reported"},
                {"name": "hypertension", "status": "reported"},
            ],
            "medications": [],
            "findings": [],
            "constraints": ["pregnancy"],
            "care_setting": "outpatient",
        }
        self.assertTrue(
            question_profile.dose_required(
                profile,
                question="در زنان باردار مبتلا به دیابت نوع ۲، چربی خون بالا و فشار خون بالا دارودرمانی چیست؟",
                query="type 2 diabetes hyperlipidemia hypertension pregnancy pharmacotherapy",
            )
        )

    def test_lab_glucose_and_egfr_values_do_not_satisfy_dose_coverage(self):
        lab_passages = [
            _passage(
                "P80",
                "800",
                "Pregestational diabetes mellitus",
                "Glycemic targets",
                "Target CGM glucose range is 63 to 140 mg/dL (3.5 to 7.8 mmol/L) daily.",
            ),
            _passage(
                "P81",
                "801",
                "Diabetic ketoacidosis in pregnancy",
                "Summary",
                "Target glucose is 100 to 150 mg/dL during pregnancy.",
            ),
            _passage(
                "P82",
                "802",
                "Metformin in type 2 diabetes",
                "Renal safety",
                "Avoid metformin when eGFR is <30 mL/min/1.73 m2.",
            ),
        ]
        for passage in lab_passages:
            with self.subTest(pid=passage.id):
                self.assertFalse(agent.dose_line(passage.text))
        profile = _pregnancy_diabetes_profile(regimen_requested=True)
        missing = agent.missing_facets(
            lab_passages,
            profile,
            query="type 2 diabetes pregnancy pharmacotherapy",
            drugs=["insulin", "metformin"],
            audience="adult",
            question="دارودرمانی و دوز دیابت نوع ۲ در بارداری چیست؟",
        )
        self.assertIn("dose", missing)

    def test_insulin_weight_based_schedule_counts_as_dose_and_regimen_role(self):
        insulin_passage = _passage(
            "P90",
            "900",
            "Pregestational diabetes mellitus: Antenatal glycemic management",
            "Insulin dosing",
            "Start initial insulin at 0.5 units/kg/day subcutaneously in divided doses for type 2 diabetes in pregnancy.",
            heading_path=("Insulin pharmacotherapy", "Insulin dosing"),
        )
        self.assertTrue(agent.dose_line(insulin_passage.text))
        profile = _pregnancy_diabetes_profile(regimen_requested=True)
        roles = regimens.regimen_roles(
            [insulin_passage],
            ["insulin"],
            profile,
            "type 2 diabetes pregnancy insulin dose",
            "adult",
        )
        self.assertIn(("insulin", "amount"), roles.get("P90", set()))
        self.assertIn(("insulin", "route"), roles.get("P90", set()))
        self.assertIn(("insulin", "interval"), roles.get("P90", set()))
