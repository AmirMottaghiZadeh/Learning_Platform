"""Phase 6 tests: conditional routing, rerank policy and dose validation/repair."""
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
import uuid

from django.test import SimpleTestCase, override_settings

from apps.ai_lab import hybrid_agent as agent, question_profile as profiles
from apps.ai_lab.passages import Passage
from apps.ai_lab.test_hybrid_agent import reference, tool
from apps.ai_retrieval import fast_retrieval, reranker


def _profile(conditions=None, constraints=None, kind="disease_question",
             objectives=None, regimen_requested=True):
    value = profiles.validate({
        "kind": kind, "objectives": objectives or ["drug_therapy"],
        "focus": "initial treatment", "regimen_requested": regimen_requested,
        "conditions": conditions or [{"name": "major depressive disorder", "status": "reported"}],
        "medications": [], "constraints": constraints or [], "findings": [],
        "care_setting": "general",
    })
    return profiles.for_question(value, "دارودرمانی اولیه افسردگی اساسی")


def _passage(identifier, text, title="Major depressive disorder: Initial treatment",
             section="Initial therapy"):
    return Passage(
        identifier, "10", title, section, text,
        {"screen": "uptodateArticle", "params": {
            "id": "10", "sectionId": "H1", "searchAnchor": "utd-" + "a" * 32,
            "searchContentHash": "b" * 64}},
        "b" * 64, heading_path=(section,),
    )


class Phase6RouterTests(SimpleTestCase):
    def test_simple_dose_question_stays_fast(self):
        profile = _profile(objectives=["dose"])
        complex_flag, _reason = fast_retrieval.needs_legacy(
            "initial antidepressant dosing", profile, intent="dose", audience="adult")
        self.assertFalse(complex_flag)

    def test_complex_cases_route_to_legacy(self):
        pregnancy = _profile(constraints=["pregnancy"])
        multi = _profile(conditions=[
            {"name": "major depressive disorder", "status": "reported"},
            {"name": "hypertension", "status": "reported"},
        ])
        interaction = _profile(kind="drug_interaction", objectives=["interaction"])
        cases = [
            ("", pregnancy, {}, "constraints"),
            ("", multi, {}, "multi_condition"),
            ("", interaction, {}, "kind"),
            ("", _profile(objectives=["differential"]), {"intent": "differential"}, "intent"),
            ("", _profile(objectives=["drug_therapy"]), {"explicit_media": True}, "media"),
            ("", _profile(objectives=["drug_therapy"]), {"audience": "pediatric"}, "pediatric"),
            ("", _profile(objectives=["drug_therapy"]), {"contexts": ["pregnancy"]}, "context"),
        ]
        for question, profile, kwargs, expected in cases:
            complex_flag, reason = fast_retrieval.needs_legacy(
                question, profile, intent=kwargs.get("intent", "drug_therapy"),
                audience=kwargs.get("audience", "general"),
                explicit_media=kwargs.get("explicit_media", False),
                contexts=kwargs.get("contexts", ()),
            )
            self.assertTrue(complex_flag, reason)
            self.assertEqual(reason, expected)


class Phase6RerankPolicyTests(SimpleTestCase):
    def _ordered(self):
        return [SimpleNamespace(id="P1"), SimpleNamespace(id="P2")]

    @override_settings(AI_LAB_RERANK_MODE="off")
    def test_mode_off_never_reranks(self):
        self.assertEqual(reranker.should_rerank({}, self._ordered())[0], False)

    @override_settings(AI_LAB_RERANK_MODE="on")
    def test_mode_on_always_reranks(self):
        self.assertEqual(reranker.should_rerank({}, self._ordered())[0], True)

    @override_settings(AI_LAB_RERANK_MODE="conditional",
                       AI_LAB_RERANK_CONDITIONAL_MIN_SCORE=0.30)
    def test_conditional_reranks_low_confidence_timeout_or_single_candidate(self):
        low = {"fast_path": True, "hierarchy": {"paragraph_scores": {"P1": 0.1, "P2": 0.2}}}
        should, details = reranker.should_rerank(low, self._ordered())
        self.assertTrue(should)
        self.assertEqual(details["reason"], "low_confidence")

        confident = {"fast_path": True, "hierarchy": {"paragraph_scores": {"P1": 0.8, "P2": 0.7}}}
        should, details = reranker.should_rerank(confident, self._ordered())
        self.assertFalse(should)
        self.assertEqual(details["reason"], "confident")

        timed_out = {**confident, "lexical_timeout": True}
        should, details = reranker.should_rerank(timed_out, self._ordered())
        self.assertFalse(should)
        self.assertEqual(details["reason"], "confident")

        normalized_fast = {"fast_path": True,
                           "hierarchy": {"paragraph_scores": {"P1": 1.0, "P2": 0.9}},
                           "vector_scores": {"P1": 0.1, "P2": 0.2}}
        should, details = reranker.should_rerank(normalized_fast, self._ordered())
        self.assertTrue(should)
        self.assertEqual(details["reason"], "low_confidence")

        should, details = reranker.should_rerank(confident, self._ordered()[:1])
        self.assertTrue(should)
        self.assertEqual(details["reason"], "single_candidate")

        should, details = reranker.should_rerank(confident, [])
        self.assertFalse(should)
        self.assertEqual(details["reason"], "no_evidence")


class Phase6DoseAuditTests(SimpleTestCase):
    def test_documented_dose_is_detected_missing_and_present(self):
        profile = _profile()
        passages = [
            _passage("P1", "For initial treatment of major depressive disorder adults, "
                           "we recommend escitalopram as a first-line SSRI."),
            _passage("P2", "Escitalopram: Initial: 10 mg once daily.", title="Escitalopram: Drug information"),
        ]
        missing = agent.dose_answer_audit(
            "توصیهٔ اولیه یک مهارکنندهٔ بازجذب سروتونین است.", passages, profile,
            drugs=["escitalopram"])
        self.assertTrue(missing["expected"])
        self.assertFalse(missing["covered"])
        self.assertEqual(missing["missing"], ["escitalopram"])

        persian = agent.dose_answer_audit(
            "دوز escitalopram برابر ۱۰ میلی‌گرم روزانه است.", passages, profile,
            drugs=["escitalopram"])
        self.assertTrue(persian["covered"])

        english = agent.dose_answer_audit(
            "Start escitalopram at 10 mg once daily.", passages, profile,
            drugs=["escitalopram"])
        self.assertTrue(english["covered"])

    def test_no_documented_dose_means_no_expected_audit(self):
        profile = _profile()
        passages = [_passage("P1", "We recommend escitalopram as first-line treatment.")]
        result = agent.dose_answer_audit(
            "توصیهٔ اولیه است.", passages, profile, drugs=["escitalopram"])
        self.assertFalse(result["expected"])
        self.assertTrue(result["covered"])
        self.assertEqual(result["missing"], [])


class Phase6AgentTests(SimpleTestCase):
    @override_settings(AI_LAB_FAST_PATH_ENABLED=True, AI_LAB_ENRICHMENT_MODE="conditional",
                       AI_LAB_TAG_SCOPED_SEARCH=False, AI_LAB_HYBRID_MAX_SEARCH_ROUNDS=1,
                       AI_LAB_RERANK_MODE="off")
    def test_complex_pregnancy_question_keeps_the_legacy_path(self):
        retriever = MagicMock()
        retriever.generation = SimpleNamespace(pk=uuid.uuid4())
        retriever.search.return_value = ([reference(1)], {"engine": "lexical"})
        profile = _profile(constraints=["pregnancy"])
        messages = [
            tool("pregnancy major depressive disorder treatment", intent="drug_therapy",
                 question_profile=profile),
            {"role": "assistant", "content": "پاسخ مستند. [P1]"},
        ]
        with patch.object(fast_retrieval, "search_fast") as fast, \
                patch.object(agent, "stream_chat",
                             side_effect=[(message, {}) for message in messages]):
            agent.answer_hybrid("دارودرمانی بارداری چگونه است؟", [], None, retriever=retriever)
        fast.assert_not_called()
        retriever.search.assert_called_once()
        audit = retriever.search.call_args.kwargs
        self.assertTrue(audit)  # legacy search was given the normal scope kwargs

    @override_settings(AI_LAB_FAST_PATH_ENABLED=True, AI_LAB_ENRICHMENT_MODE="conditional",
                       AI_LAB_FAST_TOP_K=2, AI_LAB_FAST_MAX_CHUNKS=4,
                       AI_LAB_TAG_SCOPED_SEARCH=False, AI_LAB_HYBRID_MAX_SEARCH_ROUNDS=1,
                       AI_LAB_RERANK_MODE="off", AI_LAB_DOSE_REPAIR_ENABLED=True)
    def test_missing_documented_dose_triggers_one_bounded_rewrite(self):
        retriever = MagicMock()
        retriever.generation = SimpleNamespace(pk=uuid.uuid4())
        rec = _passage("P1", "For initial treatment of major depressive disorder adults, "
                             "we recommend escitalopram as a first-line SSRI.")
        dose = _passage("P2", "Escitalopram: Initial: 10 mg once daily.",
                        title="Escitalopram: Drug information")
        audit = {
            "engine": "hybrid_fast", "fast_path": True,
            "vector_scores": {"P1": 0.9, "P2": 0.9},
            "hierarchy": {"paragraph_scores": {"P1": 0.9, "P2": 0.9}},
            "subtree_passage_ids": ["P1", "P2"], "subtree_table_ids": [],
            "source_context": {"regimen_drugs": ["escitalopram"]},
        }
        profile = _profile()
        messages = [
            tool("major depressive disorder initial antidepressant treatment",
                 intent="drug_therapy", question_profile=profile),
            {"role": "assistant", "content": "توصیهٔ اولیه یک مهارکنندهٔ بازجذب سروتونین است. [P1]"},
            {"role": "assistant", "content": "دوز escitalopram برابر ۱۰ میلی‌گرم روزانه است. [P2]"},
        ]
        with patch.object(fast_retrieval, "search_fast",
                          return_value=([rec, dose], audit)) as fast, \
                patch.object(agent, "stream_chat",
                             side_effect=[(message, {}) for message in messages]) as stream:
            result = agent.answer_hybrid("دارودرمانی اولیه افسردگی اساسی", [], None, retriever=retriever)
        self.assertEqual(fast.call_count, 1)
        self.assertEqual(stream.call_count, 3)  # plan + writer + one repair
        part = result["parts"][0]
        self.assertTrue(part["retrieval"]["dose_validation"]["repair"]["attempted"])
        self.assertTrue(part["retrieval"]["dose_validation"]["repair"]["succeeded"])
        self.assertTrue(part["retrieval"]["dose_validation"]["covered"])
        self.assertTrue(part["retrieval"]["answer_audit"]["dose_covered"])
        self.assertIn("۱۰ میلی‌گرم", part["overview_fa"])
        self.assertEqual(part["status"], "answered")

    @override_settings(AI_LAB_FAST_PATH_ENABLED=True, AI_LAB_ENRICHMENT_MODE="conditional",
                       AI_LAB_FAST_TOP_K=2, AI_LAB_FAST_MAX_CHUNKS=4,
                       AI_LAB_TAG_SCOPED_SEARCH=False, AI_LAB_HYBRID_MAX_SEARCH_ROUNDS=1,
                       AI_LAB_RERANK_MODE="off", AI_LAB_DOSE_REPAIR_ENABLED=True)
    def test_uncited_meta_rewrite_is_rejected_and_original_answer_is_kept(self):
        retriever = MagicMock()
        retriever.generation = SimpleNamespace(pk=uuid.uuid4())
        rec = _passage("P1", "For initial treatment of major depressive disorder adults, "
                             "we recommend escitalopram as a first-line SSRI.")
        dose = _passage("P2", "Escitalopram: Initial: 10 mg once daily.",
                        title="Escitalopram: Drug information")
        audit = {
            "engine": "hybrid_fast", "fast_path": True,
            "vector_scores": {"P1": 0.9, "P2": 0.9},
            "hierarchy": {"paragraph_scores": {"P1": 0.9, "P2": 0.9}},
            "subtree_passage_ids": ["P1", "P2"], "subtree_table_ids": [],
            "source_context": {"regimen_drugs": ["escitalopram"]},
        }
        profile = _profile()
        meta = ("برای بازنویسی کامل و ذکر دوز، مسیر و دفعات مصرفِ همهٔ داروهای توصیه‌شده "
                "باید ابتدا شواهد منبع را دوباره بازیابی کنم؛ در حال حاضر متن پاسخ قبلی "
                "به‌تنهایی برای تأیید دوزها کافی نیست.")
        messages = [
            tool("major depressive disorder initial antidepressant treatment",
                 intent="drug_therapy", question_profile=profile),
            {"role": "assistant", "content": "توصیهٔ اولیه یک مهارکنندهٔ بازجذب سروتونین است. [P1]"},
            {"role": "assistant", "content": meta},
        ]
        with patch.object(fast_retrieval, "search_fast",
                          return_value=([rec, dose], audit)), \
                patch.object(agent, "stream_chat",
                             side_effect=[(message, {}) for message in messages]) as stream:
            result = agent.answer_hybrid("دارودرمانی اولیه افسردگی اساسی", [], None, retriever=retriever)
        self.assertEqual(stream.call_count, 3)
        part = result["parts"][0]
        repair = part["retrieval"]["dose_validation"]["repair"]
        self.assertTrue(repair["attempted"])
        self.assertFalse(repair["succeeded"])
        self.assertEqual(repair.get("rejected"), "no_citations")
        self.assertEqual(part["status"], "partial")
        self.assertTrue(part["items"])
        self.assertIn("توصیهٔ اولیه", part["overview_fa"])
        self.assertNotIn("باید ابتدا شواهد منبع را دوباره بازیابی کنم", part["overview_fa"])
