import json
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from django.test import SimpleTestCase, override_settings
from . import structured_agent as scoped, hybrid_agent as agent
from .test_hybrid_agent import reference, tool, approved
from .test_question_profile import profile
from .provider import ProviderError


@override_settings(AI_LAB_TAG_SCOPED_SEARCH=True,AI_LAB_PLAN_CACHE_TTL_SECONDS=0,
    AI_LAB_HYBRID_MAX_SEARCH_ROUNDS=3,AI_LAB_HYBRID_CONTEXT_TOKENS=6000)
class StructuredAgentTests(SimpleTestCase):
    def retriever(self, passages):
        r=MagicMock();r.generation=SimpleNamespace(pk="test-generation")
        r.search.return_value=(passages,{"engine":"scoped"})
        return r

    def plan(self, **kwargs):
        value=profile(kind="drug_question",objectives=["adverse_effects"],regimen_requested=False,
            conditions=[],findings=[],medications=["Fixturemed"],focus="Adverse effects of Fixturemed")
        value.update(kwargs)
        return tool("Fixturemed adverse effects",lookup_kind="drug",question_profile=value)

    def test_compact_plan_and_writer_are_the_only_model_calls(self):
        r=self.retriever([reference(10,"Original important adverse reactions and source-defined qualifications.")])
        calls=[]
        def stream(messages,**kwargs):
            calls.append((messages,kwargs))
            return (self.plan() if len(calls)==1 else {"content":"عارضهٔ مستند همراه با قیود منبع. [P1]"}),{}
        published=[]
        with patch.object(scoped,"stream_chat",side_effect=stream),patch.object(agent,"chat",side_effect=approved) as verify:
            result=agent.answer_hybrid("عوارض دارو چیست؟",[],None,retriever=r,publish=published.append)
        self.assertEqual(len(calls),2)
        verify.assert_not_called()
        self.assertEqual(calls[1][1]["tool_choice"],"none")
        self.assertNotIn("tools",calls[1][1])
        self.assertLess(len(calls[0][0][0]["content"]),len(agent.AGENT_PROMPT)/2)
        self.assertEqual(result["parts"][0]["status"],"answered")
        self.assertEqual(published[0]["citations"][0]["verification"],"retrieved")
        self.assertEqual(result["parts"][0]["items"][0]["quote"],r.search.return_value[0][0].text)

    def test_missing_facet_uses_one_local_followup_without_an_extra_model_call(self):
        p=reference(10,"An original source describes the medication's adverse reactions.")
        r=self.retriever([p])
        extra=reference(20,"Monitor source-defined findings at the original monitoring interval.")
        r.search.side_effect=[([p],{}),([extra],{})]
        with patch.object(scoped,"stream_chat",side_effect=[(self.plan(objectives=["adverse_effects","monitoring"]),{}),
                ({"content":"عارضه و پایش مطابق منبع. [P1] [P2]"},{})]) as model, \
                patch.object(agent,"chat",side_effect=approved):
            result=agent.answer_hybrid("عارضه و پایش دارو چیست؟",[],None,retriever=r)
        self.assertEqual(r.search.call_count,2)
        self.assertEqual(model.call_count,2)
        self.assertEqual(result["parts"][0]["retrieval"]["searches"][1]["supplement_for"],["monitoring"])
        self.assertEqual(r.search.call_args_list[0].kwargs["question_profile"],r.search.call_args_list[1].kwargs["question_profile"])
        # The follow-up is a supplementary search: it must not pay for a second
        # rerank/media pass, and the missing aspect becomes the primary intent
        # so the appended hint word does not narrow the AND query.
        self.assertTrue(r.search.call_args_list[1].kwargs["supplement"])
        self.assertEqual(r.search.call_args_list[1].kwargs["intent"],"monitoring")

    def test_ranked_titles_reach_the_reader_before_the_expensive_expansion(self):
        p=reference(10,"An original source describes the medication's adverse reactions.")
        r=self.retriever([p])
        observed=[]
        def search(query,**kwargs):
            callback=kwargs.get("on_candidates")
            if callback:
                callback([{"id":"10","title":"Reference title"}])
            return [p],{}
        r.search.side_effect=search
        with patch.object(scoped,"stream_chat",side_effect=[(self.plan(),{}),({"content":"عارضه مطابق منبع. [P1]"},{})]), \
                patch.object(agent,"chat",side_effect=approved):
            agent.answer_hybrid("عوارض دارو چیست؟",[],None,retriever=r,observe=observed.append)
        self.assertEqual(observed[0]["type"],"question")
        self.assertEqual(observed[1]["type"],"titles")
        self.assertEqual(observed[1]["articles"],[{"id":"10","title":"Reference title"}])

    def test_a_facet_without_a_searchable_intent_does_not_start_a_second_search(self):
        p=reference(10,"Use in pregnancy is described by the original source.")
        r=self.retriever([p])
        value=self.plan(kind="disease_question",objectives=["pregnancy"],regimen_requested=False,
            conditions=[],medications=[],constraints=["nonpregnant"],focus="Use outside pregnancy")
        with patch.object(scoped,"stream_chat",side_effect=[(value,{}),({"content":"پاسخ مطابق منبع. [P1]"},{})]), \
                patch.object(agent,"chat",side_effect=approved):
            result=agent.answer_hybrid("مصرف در فرد غیرباردار چگونه است؟",[],None,retriever=r)
        # "nonpregnant" is a reporting gap, not a query the retriever can satisfy;
        # a second identical search would only repeat the first one.
        self.assertEqual(r.search.call_count,1)
        self.assertIn("nonpregnant",result["parts"][0]["coverage"])

    def test_no_source_does_not_spend_on_writer_or_verification(self):
        r=self.retriever([])
        with patch.object(scoped,"stream_chat",return_value=(self.plan(),{})) as model,patch.object(agent,"chat") as verify:
            result=agent.answer_hybrid("عوارض دارو چیست؟",[],None,retriever=r)
        model.assert_called_once();verify.assert_not_called()
        self.assertEqual(result["parts"][0]["status"],"not_found")

    def test_discovered_algorithm_is_returned_even_without_answer_paragraphs(self):
        source = reference(10, "Decision algorithm")
        source = replace(source, media=({"key": "fixture", "kind": "image", "article_id": source.article_id,
                         "title": "Decision pathway", "caption": "Original source", "is_algorithm": True},))
        retriever = self.retriever([source])
        with patch.object(scoped, "stream_chat", return_value=(self.plan(), {})) as model, patch.object(agent, "chat") as verify:
            part = agent.answer_hybrid("الگوریتم Fixturemed را نشان بده", [], None, retriever=retriever)["parts"][0]
        model.assert_called_once()
        verify.assert_not_called()
        self.assertEqual(part["status"], "answered")
        self.assertEqual(part["items"][0]["media"][0]["key"], "fixture")

    def test_numeric_formulation_fact_does_not_satisfy_a_requested_treatment_regimen(self):
        rows=[reference(10,"We recommend Fixturemed. The available solution contains 10 mg/mL.")]
        value=profile(kind="disease_question",objectives=["drug_therapy","dose"],regimen_requested=True)
        self.assertIn("dose",scoped.missing_facets(rows,value))

    def test_regimen_must_match_both_named_medication_and_indication(self):
        value = profile(kind="drug_question", medications=["Fixturemed"], objectives=["dose"], regimen_requested=True,
                        conditions=[{"name": "ConditionY", "status": "reported"}])
        comparator = reference(10, "For ConditionY, the ComparatorMed initial dose is 10 mg daily.")
        other_indication = reference(20, "For ConditionZ, the Fixturemed initial dose is 20 mg daily.")
        matching = reference(30, "For ConditionY, the Fixturemed initial dose is 30 mg daily.")
        self.assertIn("dose", scoped.missing_facets([comparator, other_indication], value))
        self.assertNotIn("dose", scoped.missing_facets([comparator, other_indication, matching], value))

    def test_writer_cannot_trigger_a_new_search(self):
        r=self.retriever([reference(10,"Original adverse effects with the source-defined constraints.")])
        with patch.object(scoped,"stream_chat",side_effect=[(self.plan(),{}),(tool("unrelated corpus search"),{})]):
            with self.assertRaisesMessage(ProviderError,"UNEXPECTED_SEARCH_TOOL"):
                agent.answer_hybrid("عوارض دارو چیست؟",[],None,retriever=r)
        self.assertEqual(r.search.call_count,1)

    def test_an_invented_citation_is_dropped_without_failing_the_search(self):
        r=self.retriever([reference(10,"Original adverse reactions with the source qualifications.")])
        with patch.object(scoped,"stream_chat",side_effect=[(self.plan(),{}),({"content":"پاسخ غیرمستند. [P999]"},{})]),patch.object(agent,"chat") as verify:
            part=agent.answer_hybrid("عوارض دارو چیست؟",[],None,retriever=r)["parts"][0]
        # One invented id must not crash the paid search; the claim is not
        # shown and no source is cited.
        self.assertEqual(part["status"],"not_found")
        self.assertEqual(part["items"],[])
        verify.assert_not_called()

    def test_stated_case_facts_and_unknowns_reach_the_writer(self):
        value=profile()
        r=self.retriever([reference(10,"Emergency initial assessment and source-defined precautions for this condition.")])
        with patch.object(scoped,"stream_chat",side_effect=[
                (tool("unconscious myocardial infarction nitroglycerin",lookup_kind="drug",intent="dose",question_profile=value),{}),
                ({"content":"اقدام مشروط مطابق وضعیت و منبع. [P1]"},{})]),patch.object(agent,"chat",side_effect=approved) as verify:
            result=agent.answer_hybrid("بیمار بیهوش است؛ اقدام مناسب چیست؟",[],None,retriever=r)
        self.assertEqual(r.search.call_args.kwargs["lookup_kind"],"topic")
        self.assertEqual(r.search.call_args.kwargs["intent"],"emergency_care")
        verify.assert_not_called()
        self.assertEqual(r.search.call_args.kwargs["question_profile"], value)
        self.assertNotIn("drug_regimen",result["parts"][0]["requirements"])
        self.assertIn("intervention_safety",result["parts"][0]["requirements"])

    def test_missing_source_regimen_remains_partial_without_fabricating_a_dose(self):
        r=self.retriever([reference(10,"We recommend the source-defined drug therapy with the original restrictions.")])
        value=profile(kind="disease_question",objectives=["drug_therapy"],conditions=[],findings=[],medications=[])
        def partial(*args,**kwargs):
            answer,meta=approved(*args)
            answer["sufficient"]=False
            answer["coverage"][2]={"requirement":"drug_regimen","status":"missing","source_ids":[]}
            return answer,meta
        with patch.object(scoped,"stream_chat",side_effect=[(tool(question_profile=value),{}),
                ({"content":"توصیهٔ دارویی مطابق متن موجود. [P1]"},{})]),patch.object(agent,"chat",side_effect=partial):
            result=agent.answer_hybrid("دارودرمانی و دوز چیست؟",[],None,retriever=r)
        self.assertEqual(result["parts"][0]["status"],"partial")
        self.assertIn("drug_regimen",result["parts"][0]["requirements"])

    def test_first_line_choice_drops_uncited_writer_blocks_without_a_dosing_search(self):
        initial = replace(reference(10, "We recommend initial therapy with Fixturemed for this subgroup."),
                          section="Initial therapy", heading_path=("Initial therapy",))
        other = reference(20, "A different passage describes management after failure.")
        retriever = self.retriever([other, initial])
        proposal = self.plan(kind="disease_question", objectives=["drug_therapy", "dose"], regimen_requested=True)
        raw = "یک ادعای بدون ارجاع.\n\nدرمان اول برای زیرگروه ذکرشده داروی نمونه است [P1]. درمان دیگری هم اضافه کنید [P2]."
        with patch.object(scoped, "stream_chat", side_effect=[(proposal, {}), ({"content": raw}, {})]), \
                patch.object(agent, "chat", side_effect=AssertionError("Unexpected final review")):
            part = agent.answer_hybrid("آرتریت روماتویید درمان خط اولش چیه", [], None, retriever=retriever)["parts"][0]
        self.assertEqual(part["status"], "answered")
        self.assertNotIn("drug_regimen", part["requirements"])
        self.assertNotIn("dose", retriever.search.call_args.kwargs["question_profile"]["objectives"])
        self.assertEqual([row["source_ids"] for row in part["answer_blocks"]], [["P1"], ["P2"]])
        self.assertEqual(part["items"][0]["quote"], initial.text)
        self.assertEqual(part["items"][0]["verification"], "cited")

    def test_normalized_query_and_population_evidence_reach_the_writer(self):
        question = "دارودرمانی زونا در بارداری"
        value = profile(kind="disease_question", objectives=["drug_therapy"], regimen_requested=True,
                        focus="Herpes zoster treatment in pregnancy", findings=[], medications=[],
                        conditions=[{"name": "herpes zoster", "status": "reported"}], constraints=["pregnancy"])
        qualified = replace(reference(20, "We recommend the source-defined regimen for pregnant patients."),
                            title="Treatment of herpes zoster", section="Pregnancy", heading_path=("Treatment", "Pregnancy"))
        distractor = replace(reference(10, "We recommend a different intervention for herpes zoster."),
                             title="Nerve blocks for herpes zoster")
        retriever = self.retriever([distractor, qualified])
        common = {"question": question, "history": [], "question_profile": value,
                  "requirements": agent._requirements(question, "drug_therapy", value)}
        budget = (scoped.token_count(scoped.ANSWER_PROMPT) + scoped.token_count(json.dumps(common, ensure_ascii=False))
                  + 64 + scoped.token_count(json.dumps(agent._evidence_payload([replace(qualified, id="P1")]),
                                                      ensure_ascii=False)))
        with override_settings(AI_LAB_HYBRID_MAX_SEARCH_ROUNDS=1, AI_LAB_HYBRID_CONTEXT_TOKENS=budget), patch.object(scoped, "stream_chat", side_effect=[
            (tool("Herpes Zoster treatment", lookup_kind="drug", question_profile=value), {}),
            ({"content": "پاسخ محدود به جمعیت سؤال. [P1]"}, {})]) as model, patch.object(agent, "chat", side_effect=approved):
            result = agent.answer_hybrid(question, [], None, retriever=retriever)
        self.assertEqual(retriever.search.call_args.args[0], "herpes zoster treatment pregnancy")
        self.assertEqual(retriever.search.call_args.kwargs["lookup_kind"], "topic")
        self.assertTrue(retriever.search.call_args.kwargs["question"].startswith(question))
        payload = json.loads(model.call_args.args[0][-1]["content"])
        self.assertEqual([row["text"] for row in payload["evidence"]["sources"]], [qualified.text])
        # The distractor is still ordered for the writer, so the fixed budget
        # omits it instead of the population-specific evidence.
        self.assertEqual(result["parts"][0]["retrieval"]["budget_omitted_passages"], 1)
        self.assertEqual(payload["question"], question)

    def test_general_regimen_does_not_close_a_population_specific_gap(self):
        value = profile(kind="disease_question", objectives=["drug_therapy"], conditions=[], medications=[],
                        constraints=["pregnancy"], findings=[], regimen_requested=True)
        general = reference(1, "For non-pregnant adults the fixture regimen is 10 mg daily.")
        self.assertIn("dose", scoped.missing_facets([general], value))
        applicable = replace(general, text="For pregnant patients the fixture regimen is 10 mg daily.")
        self.assertNotIn("dose", scoped.missing_facets([applicable], value))

    def test_each_recommended_drug_keeps_its_own_scoped_dose_in_the_writer_budget(self):
        q = "دارودرمانی زونا در بارداری"
        query = "herpes zoster treatment in pregnancy"
        value = profile(kind="disease_question", objectives=["drug_therapy"], regimen_requested=True, focus=query,
            conditions=[{"name": "herpes zoster", "status": "reported"}], medications=[], findings=[], constraints=["pregnancy"])
        topic = replace(reference(1, "We recommend FixtureA or FixtureB for herpes zoster in pregnancy."),
                        title="Herpes zoster", section="Treatment in pregnancy", heading_path=("Treatment in pregnancy",))
        def dose(n, drug, scope, line):
            return replace(reference(n, line), title=drug + ": Drug information", article_id=str(n),
                           section="Dosing", heading_path=("Dosing", scope))
        a = dose(2, "FixtureA", "Herpes zoster in pregnancy", "Oral: 10 mg daily for seven days.")
        b = dose(3, "FixtureB", "Herpes zoster in pregnancy", "Oral: 20 mg daily.")
        other = dose(4, "FixtureB", "Other condition in pregnancy", "Oral: 90 mg daily for seven days.")
        adult = dose(5, "FixtureB", "Herpes zoster in nonpregnant adults", "Oral: 99 mg daily for seven days.")
        names = ["fixturea", "fixtureb"]
        self.assertIn("dose", scoped.missing_facets([topic, a, other, adult], value, query, drugs=names))
        self.assertNotIn("dose", scoped.missing_facets([topic, a, b], value, query, drugs=names))
        r = self.retriever([])
        r.search.return_value = ([adult, other, topic, a, b], {"source_context": {"regimen_drugs": names}})
        common = {"question": q, "history": [], "question_profile": value,
                  "requirements": agent._requirements(q, "drug_therapy", value)}
        budget = (scoped.token_count(scoped.ANSWER_PROMPT) + scoped.token_count(json.dumps(common, ensure_ascii=False))
                  + 64 + scoped.token_count(json.dumps(agent._evidence_payload([topic, a, b]), ensure_ascii=False)) + 4)
        with override_settings(AI_LAB_HYBRID_CONTEXT_TOKENS=budget), patch.object(scoped, "stream_chat", side_effect=[
                (tool(query, question_profile=value), {}), ({"content": "پاسخ مستند. [P1]"}, {})]) as model, \
                patch.object(agent, "chat", side_effect=approved) as verifier:
            part = agent.answer_hybrid(q, [], None, retriever=r)["parts"][0]
        writer = json.loads(model.call_args.args[0][-1]["content"])
        self.assertEqual({row["text"] for row in writer["evidence"]["sources"]}, {topic.text, a.text, b.text})
        self.assertEqual(part["retrieval"]["regimen_components_in_writer_input"],
                         {"fixturea": ["amount", "duration", "interval", "route"],
                          "fixtureb": ["amount", "interval", "route"]})
        self.assertEqual(r.search.call_count, 1)
        self.assertEqual(model.call_count, 2)
        verifier.assert_not_called()

    def test_only_an_explicit_source_instruction_connects_a_general_adult_dose_to_pregnancy(self):
        from apps.ai_retrieval.regimens import regimen_roles
        value = profile(kind="disease_question", objectives=["drug_therapy"], medications=[],
                        constraints=["pregnancy"], conditions=[{"name": "herpes zoster", "status": "reported"}],
                        regimen_requested=True)
        source = reference(1, "For herpes zoster in pregnancy, use FixtureA at the standard adult dose.")
        dose = replace(reference(2, "Oral: 10 mg daily for seven days."), title="FixtureA: Drug information",
                       heading_path=("Dosing: Adult", "Herpes zoster"),
                       relations=({"source_id": source.id, "kind": "dose_sweep", "label": "FixtureA"},))
        def matched(parent):
            return ("fixturea", "amount") in regimen_roles([parent, dose], ["fixturea"], value).get(dose.id, ())
        self.assertTrue(matched(source))
        for text in ("For herpes zoster in pregnancy we recommend FixtureA.",
                     "For herpes zoster in pregnancy do not use FixtureA at the standard adult dose.",
                     "For herpes zoster in pregnancy use FixtureB at the standard adult dose."):
            self.assertFalse(matched(replace(source, text=text)))

    def test_gram_amount_and_separate_duration_line_are_available_for_the_same_indication(self):
        from apps.ai_retrieval.regimens import regimen_roles
        value = profile(kind="drug_question", objectives=["dose"], regimen_requested=True,
                        medications=["Fixturemed"], conditions=[{"name": "ConditionY", "status": "reported"}],
                        constraints=[])
        dose = replace(reference(1, "Oral: 1 g three times a day."), title="Fixturemed: Drug information",
                       heading_path=("Dosing: Adult", "ConditionY"))
        duration = replace(dose, id="P2", text="Duration: 7 days.")
        roles = regimen_roles([dose, duration], ["fixturemed"], value)
        self.assertEqual(roles[dose.id], {("fixturemed", part) for part in ("amount", "route", "interval")})
        self.assertEqual(roles[duration.id], {("fixturemed", "duration")})

    def test_standalone_persian_drug_uses_its_generic_even_when_the_planner_misnames_it(self):
        for question, generic in [("سیرولیموس", "sirolimus"), ("سيروليموس؟", "sirolimus"),
                                  ("تاکرولیموس", "tacrolimus")]:
            with self.subTest(question=question):
                p = replace(reference(1, "Original labeled indications and administration information."),
                            title=generic.title() + " (conventional): Drug information")
                r = self.retriever([p])
                with patch.object(scoped, "stream_chat", side_effect=[
                    (self.plan(), {}), ({"content": "اطلاعات دارو از مونوگراف آن. [P1]"}, {})]) as model:
                    part = agent.answer_hybrid(question, [], None, retriever=r)["parts"][0]
                r.search.assert_called_once()
                args, kwargs = r.search.call_args
                self.assertEqual(args, (generic,))
                self.assertEqual(kwargs["lookup_kind"], "drug")
                self.assertEqual(kwargs["question_profile"]["medications"], [generic])
                self.assertEqual(part["items"][0]["title"], p.title)
                self.assertEqual(model.call_count, 2)

    def test_context_management_article_is_recognised_for_pregnancy(self):
        from apps.ai_retrieval import evidence
        value = profile(kind="disease_question", objectives=["drug_therapy"], regimen_requested=True,
                        conditions=[{"name": "type 2 diabetes", "status": "reported"},
                                    {"name": "hyperlipidemia", "status": "reported"}],
                        medications=[], findings=[], constraints=["pregnancy"])
        prenatal = replace(reference(10), article_id="4802",
                           title="Preexisting (pregestational) diabetes mellitus: Antenatal glycemic management")
        handout = replace(reference(11), article_id="15731",
                          title="Patient education: Care during pregnancy for people with type 1 or type 2 diabetes")
        self.assertEqual(evidence.context_article_ids([prenatal, handout], value), {"4802"})

    def test_joint_conditions_ignore_stage_and_use_combined_article(self):
        from apps.ai_retrieval import evidence
        value = profile(kind="disease_question", objectives=["drug_therapy"], regimen_requested=True,
                        conditions=[{"name": "type 2 diabetes", "status": "reported"},
                                    {"name": "hypertension", "status": "reported"},
                                    {"name": "stage 2", "status": "reported"}],
                        medications=[], findings=[], constraints=[])
        stems = evidence.joint_condition_stems(value)
        self.assertEqual(len(stems), 2)  # stage 2 is a qualifier, not a comorbid condition
        self.assertTrue(all(stems))
        passage = replace(reference(10), title="Treatment of hypertension in patients with diabetes mellitus")
        self.assertIn(passage.article_id, evidence.joint_article_ids([passage], stems))
        # A differential/diagnosis question must not use comorbidity targeting.
        diagnostic = profile(kind="comparison", objectives=["differential"],
                             conditions=[{"name": "otitis media", "status": "reported"},
                                         {"name": "sinusitis", "status": "reported"}],
                             medications=[], findings=[], constraints=[])
        self.assertEqual(evidence.joint_condition_stems(diagnostic), [])

    def test_broad_multi_condition_therapy_does_not_report_every_option_dose_missing(self):
        value = profile(kind="disease_question", objectives=["drug_therapy"], regimen_requested=True,
                        conditions=[{"name": "type 2 diabetes", "status": "reported"},
                                    {"name": "hypertension", "status": "reported"}],
                        medications=[], findings=[], constraints=[])
        source = replace(reference(1, "We use combination therapy and prioritize an ACE inhibitor, ARB or "
                                      "dihydropyridine calcium channel blocker; amlodipine 5 mg daily is one option."),
                         title="Treatment of hypertension in patients with diabetes mellitus",
                         heading_path=("Choice of antihypertensive drug therapy",))
        question = "دارودرمانی افراد مبتلا به دیابت نوع دوم و فشار خون بالا چگونه است"
        self.assertNotIn("dose", scoped.missing_facets(
            [source], value, "type 2 diabetes hypertension drug therapy",
            drugs=["amlodipine", "chlorthalidone"], question=question))
        self.assertIn("dose", scoped.missing_facets(
            [source], value, "type 2 diabetes hypertension drug therapy dose",
            drugs=["amlodipine", "chlorthalidone"], question="دارودرمانی و دوز این بیماران چیست؟"))

    def test_streamed_answer_is_final_without_a_post_stream_verification_call(self):
        """The correction/verify pass used to run after streaming and hold the
        worker for an extra model call. No such call may happen now."""
        p = reference(10, "Original adverse reactions with the source-defined qualifications.")
        r = self.retriever([p])
        second = replace(reference(20, "Original monitoring schedule for the same medication."),
            article_id="20", section="Monitoring", heading_path=("Monitoring",),
            target={"screen": "uptodateArticle", "params": {"id": "20", "sectionId": "H2",
                    "searchAnchor": "utd-" + "c" * 32, "searchContentHash": "d" * 64}})
        r = self.retriever([p, second])
        with override_settings(AI_LAB_VERIFY_ENABLED=True), \
                patch.object(scoped, "stream_chat", side_effect=[
                    (self.plan(), {}),
                    ({"content": "عارضهٔ مستند. [P1]\n\nپایش منظم. [P2]"}, {})]) as model, \
                patch.object(agent, "chat", side_effect=AssertionError("post-stream verification must not run")):
            part = agent.answer_hybrid("عوارض دارو چیست؟", [], None, retriever=r)["parts"][0]
        self.assertEqual(model.call_count, 2)
        self.assertFalse(part["retrieval"]["verification"]["enabled"])
        self.assertEqual(part["retrieval"]["verification"]["dropped"], 0)
        self.assertEqual([row["source_ids"] for row in part["answer_blocks"]], [["P1"], ["P2"]])
        self.assertEqual([item["quote"] for item in part["items"]], [p.text, second.text])

    def test_a_malformed_plan_is_retried_once_before_the_search_fails(self):
        r = self.retriever([reference(10, "Original adverse reactions with the source-defined qualifications.")])
        with patch.object(scoped, "stream_chat", side_effect=[
                (tool(question_profile={"kind": "invented"}), {}), (self.plan(), {}),
                ({"content": "عارضهٔ مستند. [P1]"}, {})]) as model, \
                patch.object(agent, "chat", side_effect=approved):
            part = agent.answer_hybrid("عوارض دارو چیست؟", [], None, retriever=r)["parts"][0]
        self.assertEqual(model.call_count, 3)
        self.assertEqual(part["status"], "answered")

    def test_a_dose_paragraph_is_not_deleted_because_it_omits_the_constraint(self):
        recommendation = replace(reference(1, "For pregnant patients we recommend Fixturemed."),
                                 section="Pregnancy", heading_path=("Treatment", "Pregnancy"))
        dose = replace(reference(2, "Oral: 200 mg twice daily."), title="Fixturemed: Drug information",
                       section="Dosing", heading_path=("Dosing",))
        value = profile(kind="disease_question", objectives=["drug_therapy"], regimen_requested=True,
                        conditions=[{"name": "conditiony", "status": "reported"}],
                        medications=[], findings=[], constraints=["pregnancy"])
        ordered = scoped.ordered_evidence(
            [dose, recommendation], "conditiony treatment pregnancy",
            agent._requirements("درمان conditiony در بارداری", "drug_therapy", value),
            "درمان conditiony در بارداری", question_profile=value, intent="drug_therapy",
            lookup_kind="topic", audience="general")
        self.assertIn(dose, ordered)

    def test_monograph_dose_rows_are_ordered_before_unrelated_background(self):
        dose = replace(reference(20, "Oral: 5 to 20 mg IV every 10 minutes."), title="Fixturemed: Drug information",
                       section="Dosing: Adult", heading_path=("Dosing: Adult",))
        background = reference(30, "The epidemiology and historical background of the condition.")
        value = profile(kind="disease_question", objectives=["treatment", "dose"], regimen_requested=True,
                        conditions=[{"name": "conditiony", "status": "reported"}],
                        medications=[], findings=[], constraints=[])
        ordered = scoped.ordered_evidence(
            [background, dose], "conditiony emergency treatment",
            agent._requirements("درمان ConditionY اورژانسی چیست", "treatment", value),
            "درمان ConditionY اورژانسی چیست", question_profile=value, intent="treatment",
            lookup_kind="topic", audience="general")
        self.assertLess(ordered.index(dose), ordered.index(background))

    def test_comparative_evidence_balances_every_named_condition(self):
        value = profile(kind="comparison", objectives=["diagnosis", "differential"], regimen_requested=False,
            focus="differential diagnosis of otitis media, sinusitis, and common cold",
            conditions=[{"name": "otitis media", "status": "reported"},
                        {"name": "sinusitis", "status": "reported"},
                        {"name": "common cold", "status": "reported"}],
            medications=[], findings=[], constraints=[])
        otitis = [replace(reference(10 + index, "Acute otitis media differential diagnosis detail with otoscopy."),
                          title="Acute otitis media in children: Clinical manifestations and diagnosis",
                          section="Differential diagnosis", heading_path=("Differential diagnosis",))
                  for index in range(8)]
        sinusitis = replace(reference(50, "Acute sinusitis differential diagnosis is distinguished by facial pain."),
                            title="Acute sinusitis and rhinosinusitis in adults: Diagnosis",
                            section="Differential diagnosis", heading_path=("Differential diagnosis",))
        cold = replace(reference(60, "The common cold differential diagnosis is distinguished from rhinitis."),
                       title="The common cold in adults: Diagnosis",
                       section="Differential diagnosis", heading_path=("Differential diagnosis",))
        question = "تشخیص افتراقی اوتیت، سینوزیت و سرماخوردگی"
        ordered = scoped.ordered_evidence(
            [*otitis, sinusitis, cold], "differential diagnosis otitis media sinusitis common cold",
            agent._requirements(question, "diagnosis", value), question, question_profile=value,
            intent="diagnosis", lookup_kind="topic", audience="general")
        leading = [passage.id for passage in ordered[:6]]
        self.assertIn(sinusitis.id, leading)
        self.assertIn(cold.id, leading)

    def test_monograph_aspect_rows_are_ordered_before_background(self):
        adverse = replace(reference(20, "Significant adverse reactions include the original source toxicity."),
                          title="Fixturemed: Drug information", section="Adverse Reactions",
                          heading_path=("Adverse Reactions",))
        background = reference(30, "The epidemiology and historical background of the condition.")
        value = profile(kind="drug_question", objectives=["adverse_effects"], regimen_requested=False,
                        conditions=[], findings=[], medications=["Fixturemed"], constraints=[])
        ordered = scoped.ordered_evidence(
            [background, adverse], "fixturemed adverse effects",
            agent._requirements("عوارض Fixturemed چیست", "adverse_effects", value),
            "عوارض Fixturemed چیست", question_profile=value, intent="adverse_effects",
            lookup_kind="drug", audience="general")
        self.assertLess(ordered.index(adverse), ordered.index(background))

    def test_a_dose_line_without_the_word_dose_counts_as_dose_evidence(self):
        value = profile(kind="disease_question", objectives=["dose"], regimen_requested=True,
                        conditions=[{"name": "conditiony", "status": "reported"}],
                        medications=["Fixturemed"], findings=[], constraints=[])
        line = replace(reference(10, "For ConditionY, oral 10 mg twice daily for 7 days."),
                       title="Fixturemed: Drug information", heading_path=("Dosing", "ConditionY"))
        self.assertNotIn("dose", scoped.missing_facets([line], value))
        concentration = replace(reference(11, "For ConditionY, the solution contains 10 mg/mL."),
                                title="Fixturemed: Drug information", heading_path=("Dosing", "ConditionY"))
        self.assertIn("dose", scoped.missing_facets([concentration], value))

    def test_the_planner_sees_candidate_titles_and_its_choice_reaches_retrieval(self):
        r = self.retriever([reference(10, "Original adverse reactions with the source-defined qualifications.")])
        r.article_candidates.return_value = [{"id": "20", "title": "Candidate article title"}]
        plan = self.plan()
        plan["tool_calls"][0]["function"]["arguments"] = json.dumps({
            "query": "Fixturemed adverse effects", "lookup_kind": "drug",
            "question_profile": profile(kind="drug_question", objectives=["adverse_effects"],
                regimen_requested=False, conditions=[], findings=[], medications=["Fixturemed"],
                focus="Adverse effects of Fixturemed"), "article_ids": ["20"]})
        with patch.object(scoped, "stream_chat", side_effect=[
                (plan, {}), ({"content": "عارضهٔ مستند. [P1]"}, {})]) as model, \
                patch.object(agent, "chat", side_effect=approved):
            agent.answer_hybrid("عوارض دارو چیست؟", [], None, retriever=r)
        first = json.loads(model.call_args_list[0].args[0][-1]["content"])
        self.assertEqual(first["candidate_articles"], [{"id": "20", "title": "Candidate article title"}])
        self.assertEqual(r.search.call_args.kwargs["article_ids"], ["20"])

    @override_settings(AI_LAB_HYBRID_MODEL_ROUND=True, AI_LAB_HYBRID_MODEL_ROUND_ARTICLES=2)
    def test_one_model_round_reads_a_candidate_when_a_requested_aspect_is_missing(self):
        p = reference(10, "Original adverse reactions with the source-defined qualifications.")
        extra = reference(20, "Original monitoring schedule for this medication.")
        r = self.retriever([p])
        r.article_candidates.return_value = [{"id": "20", "title": "Monitoring article"}]
        r.read_articles.return_value = [extra]
        retrieve = {"role": "assistant", "content": None, "tool_calls": [{"id": "call_2", "type": "function",
            "function": {"name": "retrieve_articles", "arguments": json.dumps({"article_ids": ["20"]})}}]}
        with patch.object(scoped, "stream_chat", side_effect=[
                (self.plan(objectives=["adverse_effects", "monitoring"]), {}), (retrieve, {}),
                ({"content": "عارضه و پایش مطابق منبع. [P1] [P2]"}, {})]) as model, \
                patch.object(agent, "chat", side_effect=approved):
            part = agent.answer_hybrid("عارضه و پایش دارو چیست؟", [], None, retriever=r)["parts"][0]
        self.assertEqual(model.call_count, 3)
        r.read_articles.assert_called_once()
        self.assertIn(extra.text, [item["quote"] for item in part["items"]])
