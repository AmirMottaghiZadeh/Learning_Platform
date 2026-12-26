"""Phase 1 tests: documented doses reach ordering/rerank without making the
answer partial when a dose word was not explicitly requested."""
from django.test import SimpleTestCase

from apps.ai_lab import hybrid_agent as agent, question_profile as profiles
from apps.ai_lab.passages import Passage


def _passage(identifier, text, heading="Initial therapy"):
    return Passage(
        identifier, "10",
        "Major depressive disorder in adults: Initial treatment with antidepressants",
        heading, text,
        {"screen": "uptodateArticle", "params": {
            "id": "10", "sectionId": "H1", "searchAnchor": "utd-" + "a" * 32,
            "searchContentHash": "b" * 64}},
        "b" * 64, heading_path=(heading,),
    )


def _depression_profile():
    value = profiles.validate({
        "kind": "disease_question", "objectives": ["drug_therapy"],
        "focus": "initial antidepressant treatment", "regimen_requested": True,
        "conditions": [{"name": "major depressive disorder", "status": "reported"}],
        "medications": [], "constraints": [], "findings": [], "care_setting": "general",
    })
    return profiles.for_question(value, "دارودرمانی اولیه افسردگی اساسی")


class Phase1RequirementTests(SimpleTestCase):
    def test_first_line_therapy_requires_documented_regimen_without_dose_partial_gate(self):
        adjusted = _depression_profile()
        question = "دارودرمانی اولیه افسردگی اساسی"
        self.assertFalse(adjusted["regimen_requested"])
        self.assertTrue(adjusted.get("regimen_evidence"))
        self.assertFalse(profiles.dose_required(adjusted, question=question))
        requirements = profiles.requirements(adjusted)
        self.assertIn("drug_regimen", requirements)
        self.assertIn("important_restrictions", requirements)
        self.assertIn("treatment_selection", requirements)
        self.assertIn("drug_regimen",
                      agent._requirements(question, "drug_therapy", adjusted))

    def test_missing_dose_does_not_become_a_missing_facet(self):
        adjusted = _depression_profile()
        rec = _passage("P1", "For initial treatment of major depressive disorder in adults, we recommend an SSRI such as escitalopram or sertraline.")
        missing = agent.missing_facets(
            [rec], adjusted, "دارودرمانی اولیه افسردگی اساسی",
            drugs=["escitalopram"], question="دارودرمانی اولیه افسردگی اساسی",
        )
        self.assertNotIn("dose", missing)

    def test_unnamed_medications_use_documented_evidence_not_an_empty_drug_name(self):
        value = profiles.validate({
            "kind": "clinical_scenario", "objectives": ["emergency_care", "treatment"],
            "focus": "Initial evaluation and treatment for suspected bacterial meningitis",
            "regimen_requested": True,
            "conditions": [{"name": "bacterial meningitis", "status": "possible"}],
            "medications": [], "constraints": [], "findings": [], "care_setting": "emergency",
        })
        dose_row = _passage("P1", "For bacterial meningitis, ceftriaxone 2 g IV every 12 hours is recommended.")
        missing = agent.missing_facets(
            [dose_row], value, "suspected bacterial meningitis initial treatment",
            drugs=[], question="دوز درمان مننژیت باکتریایی")
        self.assertNotIn("dose", missing)
        no_dose = _passage("P2", "For bacterial meningitis, start treatment with empiric antibiotics immediately.")
        self.assertIn("dose", agent.missing_facets(
            [no_dose], value, "suspected bacterial meningitis initial treatment",
            drugs=[], question="دوز درمان مننژیت باکتریایی"))

    def test_persian_spelled_out_dose_number_counts_as_a_documented_dose(self):
        dose_row = _passage("P1", "For bacterial meningitis, ceftriaxone is recommended: 2 g IV every 12 hours.")
        value = profiles.validate({
            "kind": "disease_question", "objectives": ["treatment", "dose"],
            "focus": "bacterial meningitis treatment", "regimen_requested": True,
            "conditions": [{"name": "bacterial meningitis", "status": "reported"}],
            "medications": [], "constraints": [], "findings": [], "care_setting": "general",
        })
        value = {**value, "regimen_evidence": True}
        audit = agent.dose_answer_audit(
            "همراه vancomycin، ceftriaxone، دو گرم وریدی هر ۱۲ ساعت توصیه می‌شود.",
            [dose_row], value, drugs=["ceftriaxone"])
        self.assertTrue(audit["covered"], audit)

    def test_explicit_dose_question_still_requires_dose(self):
        value = profiles.validate({
            "kind": "disease_question", "objectives": ["dose"],
            "focus": "initial antidepressant dosing", "regimen_requested": True,
            "conditions": [{"name": "major depressive disorder", "status": "reported"}],
            "medications": [], "constraints": [], "findings": [], "care_setting": "general",
        })
        adjusted = profiles.for_question(value, "دوز دارودرمانی اولیه افسردگی اساسی")
        self.assertTrue(profiles.dose_required(
            adjusted, question="دوز دارودرمانی اولیه افسردگی اساسی"))
        self.assertIn("drug_regimen", profiles.requirements(adjusted))


class Phase1OrderingTests(SimpleTestCase):
    def test_recommended_drugs_follow_the_recommendation_paragraph(self):
        rec = _passage(
            "P1",
            "For initial treatment of major depressive disorder in adults, we recommend "
            "an SSRI such as escitalopram or sertraline.",
        )
        drugs = ["quetiapine", "lurasidone", "escitalopram", "sertraline"]
        self.assertEqual(agent.recommended_drugs([rec], drugs), ["escitalopram", "sertraline"])

    def test_pinned_dose_rows_use_recommended_drugs_not_context_order(self):
        rec = _passage(
            "P1",
            "For initial treatment of major depressive disorder in adults, we recommend "
            "an SSRI such as escitalopram or sertraline.",
        )
        escitalopram = _passage("P2", "Escitalopram: Initial: 10 mg once daily.", "Dosing: Adult")
        sertraline = _passage("P3", "Sertraline: Initial: 50 mg once daily.", "Dosing: Adult")
        quetiapine = _passage("P4", "Quetiapine: Initial: 50 mg at bedtime.", "Dosing: Adult")
        roles = {
            "P2": {("escitalopram", "amount")},
            "P3": {("sertraline", "amount")},
            "P4": {("quetiapine", "amount")},
        }
        pinned = agent._rerank_pinned_ids(
            [rec, escitalopram, sertraline, quetiapine], roles,
            ["quetiapine", "lurasidone", "escitalopram", "sertraline"],
            ["treatment_selection", "drug_regimen", "important_restrictions"],
        )
        self.assertIn("P2", pinned)
        self.assertIn("P3", pinned)
        self.assertNotIn("P4", pinned)

    def test_ordered_evidence_guarantees_recommended_drug_dose_rows_first(self):
        rec = _passage(
            "P1",
            "For initial treatment of major depressive disorder in adults, we recommend "
            "an SSRI such as escitalopram or sertraline.",
        )
        filler = _passage("P0", "Major depressive disorder is a common psychiatric condition.", "Background")
        escitalopram = _passage("P2", "Escitalopram: Initial: 10 mg once daily.", "Dosing: Adult")
        sertraline = _passage("P3", "Sertraline: Initial: 50 mg once daily.", "Dosing: Adult")
        quetiapine = _passage("P4", "Quetiapine: Initial: 50 mg at bedtime.", "Dosing: Adult")
        passages = [filler, quetiapine, escitalopram, sertraline, rec]
        roles = {
            "P2": {("escitalopram", "amount")},
            "P3": {("sertraline", "amount")},
            "P4": {("quetiapine", "amount")},
        }
        ordered = agent.ordered_evidence(
            passages,
            "major depressive disorder initial antidepressant treatment",
            ["treatment_selection", "drug_regimen", "important_restrictions"],
            question="دارودرمانی اولیه افسردگی اساسی",
            question_profile=_depression_profile(),
            intent="drug_therapy",
            regimen_drugs=["quetiapine", "lurasidone", "escitalopram", "sertraline"],
            regimen_roles=roles,
            vector_scores={"P0": 0.99, "P2": 0.65, "P3": 0.64, "P4": 0.63, "P1": 0.62},
        )
        ids = [passage.id for passage in ordered]
        self.assertIn("P1", ids)
        self.assertLess(ids.index("P2"), ids.index("P4"))
        self.assertLess(ids.index("P3"), ids.index("P4"))

    def test_recommended_drug_without_a_role_row_does_not_break_ordering(self):
        rec = _passage(
            "P1",
            "For initial treatment of major depressive disorder in adults, we recommend "
            "lurasidone or escitalopram.",
        )
        escitalopram = _passage("P2", "Escitalopram: Initial: 10 mg once daily.", "Dosing: Adult")
        ordered = agent.ordered_evidence(
            [escitalopram, rec],
            "major depressive disorder initial antidepressant treatment",
            ["treatment_selection", "drug_regimen"],
            question="دارودرمانی اولیه افسردگی اساسی",
            question_profile=_depression_profile(),
            intent="drug_therapy",
            regimen_drugs=["lurasidone", "escitalopram"],
            regimen_roles={"P2": {("escitalopram", "amount")}},
            vector_scores={"P1": 0.7, "P2": 0.6},
        )
        self.assertIn("P2", [passage.id for passage in ordered])
