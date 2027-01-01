from types import SimpleNamespace
from dataclasses import replace
from unittest.mock import MagicMock, patch
import uuid
import json

from django.test import SimpleTestCase, override_settings
from . import hybrid_agent as agent
from .provider import ProviderError
from .passages import Passage
from apps.ai_retrieval.chunking import token_count


def reference(number, text="Original reference recommendation with its source-defined qualifications."):
    return Passage("P"+str(number),"10","Reference title","Treatment",text,
        {"screen":"uptodateArticle","params":{"id":"10","sectionId":"H1","searchAnchor":"utd-"+"a"*32,"searchContentHash":"b"*64}},
        "b"*64,heading_path=("Treatment",))


def tool(query="reference treatment", **kw):
    return {"role":"assistant","content":None,"tool_calls":[{"id":"call_1","type":"function",
        "function":{"name":"search_references","arguments":json.dumps({"query":query,**kw})}}]}


def approved(*args, **kwargs):
    payload=args[2]
    source_ids=list(dict.fromkeys(s for c in payload["claims"] for s in c["source_ids"]))
    return {"supported":[c["id"] for c in payload["claims"]],"sufficient":True,
        "coverage":[{"requirement":r,"status":"supported","source_ids":source_ids} for r in payload["requirements"]]}, {"latency_ms":1}


@override_settings(AI_LAB_HYBRID_MAX_SEARCH_ROUNDS=3,AI_LAB_HYBRID_CONTEXT_TOKENS=6000,AI_LAB_TAG_SCOPED_SEARCH=False)
class HybridAgentTests(SimpleTestCase):
    def retriever(self, batches):
        r=MagicMock();r.generation=SimpleNamespace(pk=uuid.uuid4())
        r.search.side_effect=[(batch,{"engine":"lexical"}) for batch in batches]
        return r

    def test_direct_sources_arrive_before_answer_without_final_verification(self):
        r=self.retriever([[reference(i) for i in range(1,21)]])
        messages=[tool(intent="general"),{"role":"assistant","content":"پاسخ فارسی مستند با توضیح کافی. [P1]"}]
        order=[]
        def stream(*args,**kwargs):
            order.append("model")
            return messages.pop(0),{"latency_ms":1}
        def publish(event):order.append(event["citations"][0]["verification"])
        with patch.object(agent,"stream_chat",side_effect=stream) as upstream,patch.object(agent,"chat",side_effect=approved) as verifier:
            result=agent.answer_hybrid("پاسخ چیست؟",[],None,retriever=r,publish=publish)
        self.assertEqual(upstream.call_count,2)
        verifier.assert_not_called()
        self.assertEqual(order[:3],["model","retrieved","model"])
        self.assertEqual(result["parts"][0]["status"],"answered")
        self.assertNotIn("[P1]",result["parts"][0]["overview_fa"])

    def test_complementary_search_preserves_question_population_and_intent(self):
        r=self.retriever([[reference(1)],[reference(2)]])
        messages=[tool("child condition treatment",intent="drug_therapy",audience="pediatric"),
                  tool("medicine administration",lookup_kind="drug",audience="general",intent="dose"),
                  {"role":"assistant","content":"توصیه و شیوهٔ مصرف همان دارو. [P1] [P2]"}]
        with patch.object(agent,"stream_chat",side_effect=[(v,{"latency_ms":1}) for v in messages]),patch.object(agent,"chat",side_effect=approved):
            result=agent.answer_hybrid("دارودرمانی در کودکان؟",[],None,retriever=r)
        self.assertEqual(r.search.call_args_list[1].kwargs["audience"],"pediatric")
        self.assertEqual(result["parts"][0]["intent"],"drug_therapy")
        self.assertEqual(len(result["parts"][0]["items"]),2)

    def test_ordered_evidence_guarantees_a_dose_line_for_the_recommended_drug(self):
        from apps.ai_lab.test_question_profile import profile
        recommendation = replace(
            reference(1, "We suggest venlafaxine as the preferred SNRI for this patient."),
            title="Major depressive disorder in adults: Initial treatment with antidepressants",
            heading_path=("Patients with severe major depression",), section="Patients with severe major depression")
        dose = replace(
            reference(2, "Major depressive disorder (unipolar): Initial: 37.5 to 75 mg once daily."),
            title="Venlafaxine: Drug information", heading_path=("Dosing: Adult",), section="Dosing: Adult")
        ordered = agent.ordered_evidence(
            [recommendation, dose], "severe major depressive disorder treatment",
            ["treatment_selection", "drug_regimen"], question="درمان افسردگی اساسی",
            question_profile=profile(kind="disease_question", objectives=["drug_therapy"],
                                     regimen_requested=True),
            intent="drug_therapy", regimen_roles=None,
            vector_scores={recommendation.id: 0.9, dose.id: 0.2},
            regimen_drugs=["venlafaxine"])
        self.assertIn(dose.id, [p.id for p in ordered[:2]])

    def test_cut_off_answer_stream_is_reset_and_asked_once_more(self):
        r=self.retriever([[reference(1)]])
        messages=[tool(),ProviderError("PROVIDER_STREAM_INCOMPLETE"),
                  {"role":"assistant","content":"پاسخ فارسی مستند با توضیح کافی. [P1]"}]
        events=[]
        def stream(*args, **kwargs):
            item = messages.pop(0)
            if isinstance(item, Exception):
                raise item
            return item, {}
        with patch.object(agent,"stream_chat",side_effect=stream), patch.object(agent,"chat",side_effect=approved):
            result=agent.answer_hybrid("سؤال؟",[],None,retriever=r,on_event=events.append)
        self.assertEqual(result["parts"][0]["status"],"answered")
        self.assertTrue(any(e.get("type")=="answer_reset" for e in events))

    def test_second_cut_off_still_fails_loudly(self):
        r=self.retriever([[reference(1)]])
        messages=[tool(),ProviderError("PROVIDER_STREAM_INCOMPLETE"),ProviderError("PROVIDER_STREAM_INCOMPLETE")]
        def stream(*args, **kwargs):
            item = messages.pop(0)
            if isinstance(item, Exception):
                raise item
            return item, {}
        with patch.object(agent,"stream_chat",side_effect=stream), patch.object(agent,"chat",side_effect=approved):
            with self.assertRaisesMessage(ProviderError,"PROVIDER_STREAM_INCOMPLETE"):
                agent.answer_hybrid("سؤال؟",[],None,retriever=r)

    def test_validated_planner_tag_queries_reach_the_retriever(self):
        r = self.retriever([[reference(1)]])
        messages = [
            tool("major depressive disorder treatment",
                 tag_queries=["major depressive disorder treatment", "severe depression treatment"]),
            {"role": "assistant", "content": "پاسخ فارسی مستند با توضیح کافی. [P1]"},
        ]
        with patch.object(agent.persian, "normalize_tag_queries",
                          return_value=["major depressive disorder treatment", "severe depression treatment"]), \
                patch.object(agent, "stream_chat", side_effect=[(m, {}) for m in messages]):
            agent.answer_hybrid("دارودرمانی افسردگی اساسی شدید", [], None, retriever=r)
        sent = r.search.call_args.kwargs["tag_queries"]
        self.assertEqual(sent[:2], ["major depressive disorder treatment", "severe depression treatment"])
        self.assertIn("major depressive disorder", sent)
        self.assertLessEqual(len(sent), 8)

    def test_tag_queries_shape_is_validated_by_the_search_tool(self):
        call = {"function": {"name": "search_references", "arguments": json.dumps({
            "query": "depression treatment", "tag_queries": ["severe depression"],
        })}}
        self.assertEqual(agent._arguments(call)["tag_queries"], ["severe depression"])
        for bad in ([], [""], ["x"], ["a"] * 9,
                    ["sk-" + "a" * 20]):
            call = {"function": {"name": "search_references", "arguments": json.dumps({
                "query": "depression treatment", "tag_queries": bad,
            })}}
            with self.assertRaisesMessage(ProviderError, "INVALID_SEARCH_TOOL_ARGUMENTS"):
                agent._arguments(call)

    def test_an_invented_citation_is_dropped_without_failing_the_search(self):
        r=self.retriever([[reference(1)]])
        with patch.object(agent,"stream_chat",side_effect=[(tool(),{}),({"content":"پاسخ جعلی. [P999]"},{})]),patch.object(agent,"chat") as verify:
            result=agent.answer_hybrid("سؤال مرجع؟",[],None,retriever=r)
        # An invented id must not crash the paid search; the unsupported claim
        # is simply not shown and no source is cited.
        self.assertEqual(result["parts"][0]["status"],"not_found")
        self.assertEqual(result["parts"][0]["items"],[])
        verify.assert_not_called()

    def test_missing_regimen_is_partial_and_never_a_complete_cached_answer(self):
        r=self.retriever([[reference(1)]])
        def incomplete(*args, **kwargs):
            value,meta=approved(*args)
            value["sufficient"]=False
            value["coverage"][2]={"requirement":"drug_regimen","status":"missing","source_ids":[]}
            return value,meta
        with patch.object(agent,"stream_chat",side_effect=[(tool(intent="treatment"),{}),({"content":"توصیهٔ درمانی مستند. [P1]"},{})]),patch.object(agent,"chat",side_effect=incomplete):
            result=agent.answer_hybrid("خط اول درمان و دوز آن چیست؟",[],None,retriever=r)
        self.assertEqual(result["parts"][0]["status"],"partial")
        self.assertEqual(len(result["parts"][0]["items"]),1)

    def test_no_new_evidence_forces_final_answer_without_time_cutoff(self):
        r=self.retriever([[]])
        with patch.object(agent,"stream_chat",side_effect=[(tool(),{}),({"content":"متن کافی پیدا نشد."},{})]) as upstream,patch.object(agent,"chat") as verify:
            result=agent.answer_hybrid("سؤال؟",[],None,retriever=r)
        self.assertEqual(upstream.call_args_list[-1].kwargs["tool_choice"],"none")
        verify.assert_not_called()
        self.assertEqual(result["parts"][0]["status"],"not_found")

    def test_unknown_tools_and_invalid_arguments_never_reach_the_database(self):
        for message in [tool(query="sk-"+"x"*25),tool(keywords=["sk-"+"x"*25]),tool(audience=["adult"]),tool(intent="invented"),
                        {"tool_calls":[{"function":{"name":"run_sql","arguments":"{}"}}]}]:
            r=self.retriever([])
            with self.subTest(message=message),patch.object(agent,"stream_chat",return_value=(message,{})):
                with self.assertRaises(ProviderError):agent.answer_hybrid("سؤال؟",[],None,retriever=r)
            r.search.assert_not_called()

    def test_long_storage_ids_become_short_handles_without_changing_original_citation_target(self):
        original=reference(1427839)
        r=self.retriever([[original]])
        with patch.object(agent,"stream_chat",side_effect=[(tool(),{}),({"content":"پاسخ معتبر فارسی. [P1]"},{})]),patch.object(agent,"chat",side_effect=approved):
            result=agent.answer_hybrid("سؤال مرجع؟",[],None,retriever=r)
        item=result["parts"][0]["items"][0]
        self.assertEqual(item["source_id"],"P1")
        self.assertEqual(item["target"],original.target)
        self.assertEqual(item["quote"],original.text)
        self.assertEqual(original.id,"P1427839")

    def test_english_only_answer_is_rejected_before_paid_verification(self):
        r=self.retriever([[reference(1)]])
        with patch.object(agent,"stream_chat",side_effect=[(tool(),{}),({"content":"An English-only answer. [P1]"},{})]),patch.object(agent,"chat") as verify:
            with self.assertRaisesMessage(ProviderError,"INVALID_MODEL_OUTPUT"):
                agent.answer_hybrid("سؤال مرجع؟",[],None,retriever=r)
        verify.assert_not_called()

    def test_complementary_search_discards_unused_text_from_all_model_history(self):
        first=reference(1,"Retained source recommendation with its original qualifications.")
        unused=reference(2,"UNUSED_SOURCE_TEXT_MUST_NOT_BE_RESENT")
        dose=reference(3,"Additional original source dosing regimen.")
        r=self.retriever([[first,unused],[dose]])
        messages=[tool("Condition treatment",intent="treatment"),
                  tool("Fixturemed dose",intent="dose",retain_source_ids=["P1"]),
                  {"role":"assistant","content":"توصیه و دوز مستند. [P1] [P3]"}]
        snapshots=[]
        def stream(history,**kwargs):
            snapshots.append(json.loads(json.dumps(history)))
            return messages.pop(0),{}
        with patch.object(agent,"stream_chat",side_effect=stream),patch.object(agent,"chat",side_effect=approved) as verifier:
            result=agent.answer_hybrid("دارودرمانی چیست؟",[],None,retriever=r)
        self.assertNotIn("UNUSED_SOURCE_TEXT_MUST_NOT_BE_RESENT",json.dumps(snapshots[-1]))
        self.assertIn(first.text,json.dumps(snapshots[-1]))
        self.assertIn(dose.text,json.dumps(snapshots[-1]))
        self.assertNotIn("retain_source_ids",r.search.call_args_list[1].kwargs)
        self.assertTrue(r.search.call_args_list[0].kwargs["question"].startswith("دارودرمانی چیست"))
        self.assertEqual({p["source_id"] for p in result["parts"][0]["items"]},{"P1","P3"})
        verifier.assert_not_called()

    def test_unknown_retained_source_fails_before_another_search(self):
        r=self.retriever([[reference(1)]])
        with patch.object(agent,"stream_chat",side_effect=[(tool(),{}),(tool("other",retain_source_ids=["P999"]),{})]),patch.object(agent,"chat") as verify:
            with self.assertRaisesMessage(ProviderError,"UNKNOWN_SOURCE_ID"):
                agent.answer_hybrid("سؤال؟",[],None,retriever=r)
        self.assertEqual(r.search.call_count,1)
        verify.assert_not_called()

    def test_retired_source_citation_is_never_shown(self):
        r=self.retriever([[reference(1)],[reference(2)]])
        messages=[tool(),tool("replacement",retain_source_ids=[]),{"content":"پاسخ با ارجاع حذف‌شده. [P1]"}]
        with patch.object(agent,"stream_chat",side_effect=[(v,{}) for v in messages]),patch.object(agent,"chat") as verify:
            result=agent.answer_hybrid("سؤال؟",[],None,retriever=r)
        verify.assert_not_called()
        self.assertEqual(result["parts"][0]["status"],"not_found")
        self.assertEqual(result["parts"][0]["items"],[])

    def test_token_ceiling_cannot_admit_a_dose_without_its_attached_restriction(self):
        dose=replace(reference(10,"Original oral 10 mg daily."),ordinal=1)
        guard=replace(reference(20,"However, do not use this regimen in the excluded population."),ordinal=2)
        capacity=token_count(json.dumps(agent._evidence_payload([replace(dose,id="P1")]),ensure_ascii=False))+1
        evidence,bindings={},{}
        with override_settings(AI_LAB_HYBRID_CONTEXT_TOKENS=capacity):
            agent._admit_evidence(evidence,bindings,[dose,guard])
        self.assertNotIn(dose.id,bindings)
        self.assertFalse(any(p.text==dose.text for p in evidence.values()))

    def test_a_full_budget_stops_tokenizing_the_remaining_candidates(self):
        first = reference(10, "Short source.")
        rest = [reference(number, "x" * 2000) for number in range(11, 41)]
        capacity = token_count(json.dumps(agent._evidence_payload([first]), ensure_ascii=False))
        evidence, bindings = {}, {}
        with override_settings(AI_LAB_HYBRID_CONTEXT_TOKENS=capacity), \
                patch.object(agent, "_evidence_payload", wraps=agent._evidence_payload) as payload:
            fresh = agent._admit_evidence(evidence, bindings, [first, *rest])
        self.assertEqual(len(fresh), 1)
        # One initial count and one exact admission check; a full budget must
        # not rebuild and tokenize the payload for every remaining candidate.
        self.assertLessEqual(payload.call_count, 3)

    def test_answer_sanitizer_removes_bidi_marks_and_repairs_mixed_drug_names(self):
        self.assertEqual(agent.sanitize_answer_text("بن\u2066aze\u2069پریل"),
                         "benazepril")
        self.assertEqual(agent.sanitize_answer_text("متن فارسی سالم"), "متن فارسی سالم")

    def test_citation_formatting_keeps_uncited_writer_text_by_default(self):
        sources = [reference(1)]
        with override_settings(AI_LAB_DROP_UNCITED_TEXT=False):
            blocks, uncited = agent._claims("عنوان پاسخ\n\nمتن مدل. [P1]\n\nمدت مصرف در منبع نیامده است.", sources)
        self.assertTrue(uncited)
        self.assertEqual(agent.answer_blocks(blocks), [
            {"text_fa": "عنوان پاسخ", "source_ids": []},
            {"text_fa": "متن مدل.", "source_ids": ["P1"]},
            {"text_fa": "مدت مصرف در منبع نیامده است.", "source_ids": []}])

    def test_citation_formatting_drops_uncited_writer_text_when_enabled(self):
        sources = [reference(1)]
        with override_settings(AI_LAB_DROP_UNCITED_TEXT=True):
            blocks, uncited = agent._claims("عنوان پاسخ\n\nمتن مدل. [P1]\n\nمدت مصرف در منبع نیامده است.", sources)
        self.assertTrue(uncited)
        self.assertEqual(agent.answer_blocks(blocks), [
            {"text_fa": "متن مدل.", "source_ids": ["P1"]}])

    def test_unknown_citation_tag_keeps_sentence_without_emitting_fake_chip_by_default(self):
        sources = [reference(1)]
        with override_settings(AI_LAB_DROP_UNCITED_TEXT=False):
            blocks, uncited = agent._claims("ادعای بی‌منبع. [P999]\n\nادعای معتبر. [P1]", sources)
        self.assertTrue(uncited)
        self.assertEqual(agent.answer_blocks(blocks), [
            {"text_fa": "ادعای بی‌منبع.", "source_ids": []},
            {"text_fa": "ادعای معتبر.", "source_ids": ["P1"]}])
        with override_settings(AI_LAB_DROP_UNCITED_TEXT=True):
            strict_blocks, strict_uncited = agent._claims("ادعای بی‌منبع. [P999]\n\nادعای معتبر. [P1]", sources)
        self.assertTrue(strict_uncited)
        self.assertEqual(agent.answer_blocks(strict_blocks), [
            {"text_fa": "ادعای معتبر.", "source_ids": ["P1"]}])

    def test_a_leading_citation_and_a_markdown_heading_keep_their_sentences(self):
        blocks, uncited = agent._claims(
            "- [P1] داروی خط اول مطابق منبع.\n\n### عنوان\n\nمتن دوم. [P2]",
            [reference(1), reference(2)])
        self.assertEqual([(block["text"], block["source_ids"]) for block in blocks],
                         [("داروی خط اول مطابق منبع.", ["P1"]), ("متن دوم.", ["P2"])])
        self.assertFalse(uncited)

    def test_repeated_group_heading_is_hoisted_once_from_consecutive_bullets(self):
        claims = [
            {"text": "**نتیجهٔ کلی:** متن اول.", "source_ids": ["P1"], "quotes": []},
            {"text": "- **ارزیابی کنار تخت در ناپایداری پایدار:** اکوکاردیوگرافی.",
             "source_ids": ["P2"], "quotes": ["Echo phrase"]},
            {"text": "- **ارزیابی کنار تخت در ناپایداری پایدار:** سونوگرافی.",
             "source_ids": ["P3"], "quotes": []},
            {"text": "**ملاحظات مهم:** یک نکته.", "source_ids": ["P4"], "quotes": []},
        ]
        collapsed = agent.collapse_repeated_headings(claims)
        self.assertEqual([(item["text"], item["source_ids"]) for item in collapsed], [
            ("**نتیجهٔ کلی:** متن اول.", ["P1"]),
            ("**ارزیابی کنار تخت در ناپایداری پایدار:**", []),
            ("- اکوکاردیوگرافی.", ["P2"]),
            ("- سونوگرافی.", ["P3"]),
            ("**ملاحظات مهم:** یک نکته.", ["P4"]),
        ])
        # The content claim keeps its quotes; the hoisted heading has none.
        self.assertEqual(collapsed[2]["quotes"], ["Echo phrase"])
        self.assertEqual(collapsed[1]["quotes"], [])

    def test_single_or_different_heading_prefixes_are_not_changed(self):
        claims = [
            {"text": "**عنوان یک:** متن یک.", "source_ids": ["P1"], "quotes": []},
            {"text": "**عنوان دو:** متن دو.", "source_ids": ["P2"], "quotes": []},
        ]
        self.assertEqual(agent.collapse_repeated_headings(claims), claims)
        self.assertEqual(agent.collapse_repeated_headings(claims[:1]), claims[:1])

    def test_existing_standalone_heading_is_not_duplicated_by_the_group(self):
        claims = [
            {"text": "**ارزیابی کنار تخت:**", "source_ids": [], "quotes": []},
            {"text": "ارزیابی کنار تخت: اکوکاردیوگرافی.", "source_ids": ["P2"], "quotes": []},
            {"text": "ارزیابی کنار تخت: سونوگرافی.", "source_ids": ["P3"], "quotes": []},
        ]
        collapsed = agent.collapse_repeated_headings(claims)
        self.assertEqual([item["text"] for item in collapsed],
                         ["**ارزیابی کنار تخت:**", "اکوکاردیوگرافی.", "سونوگرافی."])

    def test_persian_digits_variants_and_ranges_become_real_clickable_source_ids(self):
        sources = [reference(1), reference(2), reference(3)]
        blocks, uncited = agent._claims(
            "**نتیجهٔ کلی:**\n"
            "دوز آغازین ۵۰۰ میلی‌گرم است [P۱].\n"
            "**گزینه‌های دارویی:**\n"
            "گزینهٔ اول (P2) و گزینهٔ دوم 【P3】.\n"
            "جمع‌بندی [P1-P3].",
            sources,
        )
        self.assertEqual(
            [(block["text"], block["source_ids"]) for block in blocks],
            [
                ("**نتیجهٔ کلی:**", []),
                ("دوز آغازین ۵۰۰ میلی‌گرم است.", ["P1"]),
                ("**گزینه‌های دارویی:**", []),
                ("گزینهٔ اول", ["P2"]),
                ("و گزینهٔ دوم.", ["P3"]),
                ("جمع‌بندی.", ["P1", "P2", "P3"]),
            ],
        )
        self.assertTrue(uncited)


class MonographMatchingTests(SimpleTestCase):
    def test_combination_monograph_precedes_single_ingredient_monograph(self):
        from unittest.mock import patch
        from . import monographs
        rows = (
            ("8676", "Amoxicillin and clavulanate: Drug information"),
            ("8673", "Amoxicillin: Drug information"),
            ("9000", "Unrelated: Drug information"),
        )
        with patch.object(monographs, "_catalog", return_value=rows), \
                patch.object(monographs, "title_candidates", side_effect=[
                    (("8673", "Amoxicillin: Drug information"),), ()
                ]):
            result = monographs.matched_candidates(
                "generation", "amoxicillin clavulanate renal dosing", ["amoxicillin"])
        self.assertEqual(result[0][0], "8676")
        self.assertEqual([row[0] for row in result], ["8676", "8673"])

    def test_first_named_medication_keeps_its_monograph_order(self):
        from unittest.mock import patch
        from . import monographs
        with patch.object(monographs, "_catalog", return_value=()), \
                patch.object(monographs, "title_candidates", side_effect=[
                    (("9630", "Methotrexate: Drug information"),),
                    (("9548", "Leucovorin: Drug information"),),
                    (),
                ]):
            result = monographs.matched_candidates(
                "generation", "methotrexate leucovorin dosing",
                ["methotrexate", "leucovorin"])
        self.assertEqual([row[0] for row in result], ["9630", "9548"])
