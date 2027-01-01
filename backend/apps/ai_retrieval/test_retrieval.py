from io import StringIO
from types import SimpleNamespace
import time
from unittest.mock import patch

from django.core.management import call_command
from django.test import SimpleTestCase, TestCase, override_settings
from django.db import connections
from django.test.utils import CaptureQueriesContext
from apps.core.exceptions import PlatformAPIError
from apps.ai_lab import test_reference_index as fixtures
from apps.ai_lab.models import ReferenceParagraph
from apps.ai_lab.provider import ProviderError
from apps.uptodate import services as utd
from . import indexing, source_context
from .models import RetrievalGeneration, SearchAlias, SearchConcept, SearchChunk
from .retrieval import HybridRetriever


class HybridRetrievalTests(TestCase):
    databases = "__all__"
    setUp_source = fixtures.ReferenceIndexTests.setUp
    write_article = fixtures.ReferenceIndexTests.write_article
    add_title = fixtures.ReferenceIndexTests.add_title
    build_reference = fixtures.ReferenceIndexTests.build

    def setUp(self):
        self.setUp_source()
        self.write_article("3851", fixtures.html("Dosing: Pediatric", "Nocturnal enuresis: original pediatric source qualifications and regimen."), title="Pediatric reference")
        self.add_title("3852")
        self.write_article("3852", fixtures.html("Dosing: Adult", "Nocturnal enuresis: original adult source qualifications and regimen."), title="Adult reference")
        self.build_reference()
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        self.request = SimpleNamespace(user=SimpleNamespace(pk="diagnostic", is_authenticated=True, is_staff=True))

    def retriever(self):
        return HybridRetriever(self.request, generation=self.generation)

    def test_canonical_text_anchor_hash_and_population_survive_direct_lookup(self):
        passages, audit = self.retriever().search("nocturnal enuresis", audience="pediatric", intent="dose")
        self.assertTrue(passages)
        self.assertEqual({p.article_id for p in passages}, {"3851"})
        self.assertEqual(audit["degraded"], "HYBRID_EMBEDDINGS_NOT_READY")
        for passage in passages:
            row = ReferenceParagraph.objects.get(pk=int(passage.id[1:]))
            self.assertEqual(passage.text, row.text)
            self.assertEqual(passage.target["params"]["searchAnchor"], row.source_anchor)
            self.assertEqual(passage.target["params"]["searchContentHash"], passage.content_hash)
            self.assertEqual(passage.ordinal,row.ordinal)

    @override_settings(AI_LAB_EMBEDDING_WAIT_SECONDS=0.05, AI_LAB_SCOPED_EMBEDDING_WAIT_SECONDS=0.05,
                       AI_LAB_TAG_SCOPED_SEARCH=True)
    def test_slow_embedding_degrades_to_scoped_lexical_without_stalling_the_search(self):
        retriever = self.retriever()
        retriever.generation.embedding_ready = True
        retriever.scope.bind(["3851"], pinned=True)

        def slow_semantic(*args, **kwargs):
            time.sleep(1.5)
            return {}, {}

        retriever.semantic_scores = slow_semantic
        started = time.monotonic()
        passages, audit = retriever.search("nocturnal enuresis", audience="pediatric", intent="dose")
        elapsed = time.monotonic() - started
        self.assertLess(elapsed, 1.0)
        self.assertEqual(audit["degraded"], "EMBEDDING_TIMEOUT")
        self.assertTrue(passages)
        self.assertEqual({passage.article_id for passage in passages}, {"3851"})

    @override_settings(AI_LAB_HYBRID_TOP_K=1, AI_LAB_TAG_SCOPED_SEARCH=True)
    def test_first_line_question_reaches_initial_subheading_when_query_omits_line(self):
        self.write_article("3851", """<div id="topicText">
            <p class="headingAnchor" id="H1"><span class="h1">Initial treatment</span></p>
            <p>For newly diagnosed patients, we recommend Fixturemed, subject to the source restrictions.</p>
            <p class="headingAnchor" id="H2"><span class="h1">Treatment of refractory disease</span></p>
            <p>Rheumatoid arthritis: rheumatoid arthritis management after failure is Differentmed.</p></div>""",
            title="Rheumatoid arthritis management")
        self.build_reference()
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        concept = SearchConcept.objects.create(generation=self.generation, source_id="ra", topic_lists=["3851", "", "", "", ""])
        SearchAlias.objects.create(generation=self.generation, concept=concept, alias="rheumatoid arthritis", weight=100)
        profile = {"kind": "disease_question", "focus": "First-line selection", "objectives": ["drug_therapy"]}
        rows, audit = self.retriever().search("rheumatoid arthritis", question="آرتریت روماتویید درمان خط اولش چیه",
                                             intent="drug_therapy", question_profile=profile)
        self.assertEqual(audit["selected_chunks"], 1)
        self.assertTrue(any("newly diagnosed" in p.text for p in rows))
        # Later-line/refractory content is complementary, not excluded.
        self.assertTrue(any("Differentmed" in p.text for p in rows))

    def test_ranked_articles_are_reported_before_source_context_expansion(self):
        seen = []
        original = source_context.expand

        def expand(*args, **kwargs):
            self.assertTrue(seen, "titles must be reported before the expansion")
            return original(*args, **kwargs)

        with patch("apps.ai_retrieval.source_context.expand", side_effect=expand):
            self.retriever().search("nocturnal enuresis", intent="dose", on_candidates=seen.append)
        self.assertTrue(seen)
        self.assertTrue(all(set(item) == {"id", "title"} for item in seen[0]))

    @override_settings(AI_LAB_HYBRID_TOP_K=1)
    def test_a_supplement_search_skips_media(self):
        with patch("apps.ai_retrieval.media.search", return_value=[]) as media_search:
            _, audit = self.retriever().search("nocturnal enuresis", intent="dose")
        media_search.assert_called()
        self.assertFalse(audit["supplement"])
        self.assertNotIn("rerank", audit)

        with patch("apps.ai_retrieval.media.search") as supplement_media:
            passages, audit = self.retriever().search("nocturnal enuresis", intent="dose", supplement=True)
        supplement_media.assert_not_called()
        self.assertTrue(audit["supplement"])
        self.assertTrue(passages)

    def test_article_quota_is_consumed_only_for_focused_evidence(self):
        def focus(rows,*args,**kwargs):
            selected=[row for row in rows if row.article_id=="3851"]
            return selected,{"selected_text_tokens":1}
        with patch("apps.ai_retrieval.retrieval.evidence.focus_passages",side_effect=focus),\
                patch("apps.ai_retrieval.retrieval.require_feature") as permission:
            passages,_=self.retriever().search("nocturnal enuresis")
        self.assertTrue(passages)
        consumed=[call.kwargs["item"] for call in permission.call_args_list if call.kwargs.get("consume")]
        self.assertEqual(consumed,["3851"])

    def test_tag_queries_merge_topic_lists_and_boost_shared_topics(self):
        for alias, topics in [
            ("major depressive disorder treatment", ["3852", "3851", "3853"]),
            ("severe depression treatment", ["3852", "3854", "3851"]),
        ]:
            concept = SearchConcept.objects.create(
                generation=self.generation, source_id="tag-" + alias.split()[0],
                topic_lists=[",".join(topics), "", "", ""])
            SearchAlias.objects.create(generation=self.generation, concept=concept, alias=alias, weight=10)
        ids, groups = self.retriever().tag_topic_ids(
            ["major depressive disorder treatment", "severe depression treatment"], "general")
        # 3852 is the top result of both lists, so it outranks either list's
        # unique tail; every tag query keeps its own ordered group for auditing.
        self.assertEqual(ids[0], "3852")
        self.assertEqual(len(groups), 2)
        self.assertEqual(groups[0][0], "3852")
        self.assertEqual(groups[1][0], "3852")

    def test_tag_queries_are_the_primary_article_order_before_title_heuristics(self):
        for alias, topics in [
            ("major depressive disorder treatment", ["3852", "3851"]),
            ("severe depression treatment", ["3851", "3852"]),
        ]:
            concept = SearchConcept.objects.create(
                generation=self.generation, source_id="order-" + alias.split()[0],
                topic_lists=[",".join(topics), "", "", ""])
            SearchAlias.objects.create(generation=self.generation, concept=concept, alias=alias, weight=10)
        retriever = self.retriever()
        identifiers = retriever.catalog_ids(
            "depression treatment", "general",
            tag_queries=["major depressive disorder treatment", "severe depression treatment"])
        self.assertEqual(identifiers[:2], ["3852", "3851"])
        rows = retriever.article_candidates(
            "depression treatment", audience="general", intent="drug_therapy", lookup_kind="topic",
            profile={"kind": "disease_question", "objectives": ["drug_therapy"], "focus": "treatment",
                     "regimen_requested": True, "conditions": [{"name": "major depressive disorder",
                     "status": "reported"}], "medications": [], "findings": [], "constraints": [],
                     "care_setting": "general"},
            limit=2, tag_queries=["major depressive disorder treatment", "severe depression treatment"])
        self.assertEqual([row["id"] for row in rows], ["3852", "3851"])

    def test_tag_order_does_not_bypass_the_audience_gate(self):
        concept = SearchConcept.objects.create(
            generation=self.generation, source_id="audience-tag",
            topic_lists=["3851,3852", "", "", ""])
        SearchAlias.objects.create(generation=self.generation, concept=concept, alias="condition", weight=10)
        rows = self.retriever().article_candidates(
            "condition", audience="adult", intent="treatment", lookup_kind="topic",
            limit=1, tag_queries=["condition"])
        self.assertEqual([row["id"] for row in rows], ["3852"])

        concept = SearchConcept.objects.create(generation=self.generation, source_id="alias", topic_lists=["3851", "", "", "", ""])
        SearchAlias.objects.create(generation=self.generation, concept=concept, alias="unusual synonym", weight=10)
        with patch.object(utd, "_search_catalog", side_effect=AssertionError("No cold catalog at request time")):
            passages, audit = self.retriever().search("unusual synonym", audience="pediatric", intent="dose")
        self.assertTrue(passages)
        self.assertEqual(passages[0].article_id, "3851")
        self.assertGreater(audit["tagging_candidates"], 0)

    def test_tagging_binds_the_scope_before_any_paragraph_ranking(self):
        concept=SearchConcept.objects.create(generation=self.generation,source_id="scope",topic_lists=["3851","","",""])
        SearchAlias.objects.create(generation=self.generation,concept=concept,alias="scoped synonym",weight=100)
        with CaptureQueriesContext(connections[indexing.alias()]) as queries:
            _,audit=self.retriever().search("scoped synonym",audience="pediatric",intent="dose")
        ranked=[q["sql"] for q in queries if "ts_rank" in q["sql"]]
        self.assertTrue(ranked)
        # Phase 2: the bound tag scope is a hard article boundary for the
        # lexical channel too, including the first topic search.
        self.assertTrue(all("3851" in sql for sql in ranked))
        self.assertTrue(audit["lexical_scoped"])
        self.assertEqual(audit["scope"]["roots"],["3851"])
        self.assertFalse(audit["scope"]["initial_fallback"])

    def test_first_topic_semantic_scores_are_limited_to_the_bound_scope(self):
        concept = SearchConcept.objects.create(
            generation=self.generation, source_id="semantic-scope",
            topic_lists=["3851", "", "", ""])
        SearchAlias.objects.create(generation=self.generation, concept=concept,
                                   alias="scoped semantic condition", weight=100)
        retriever = self.retriever()
        retriever.generation.embedding_ready = True
        with patch.object(retriever, "semantic_scores", return_value=({}, {"requests": 0})) as semantic, \
                patch.object(retriever, "lexical_ids", return_value=([], [])):
            _, audit = retriever.search("scoped semantic condition", intent="treatment")
        self.assertEqual(semantic.call_args.kwargs["source_ids"], ["3851"])
        self.assertEqual(audit["semantic_source_ids"], ["3851"])
        self.assertTrue(audit["lexical_scoped"])

    def test_tier1_fallback_expands_to_the_next_tag_root(self):
        retriever = self.retriever()
        retriever.scope.bind(["3851"])
        retriever._tag_candidate_ids = ["3851", "3852"]
        self.assertTrue(retriever._maybe_scope_fallback(
            "condition", "general", "treatment", "topic", None, "no_passages"))
        self.assertEqual(retriever.scope.roots, ("3851", "3852"))
        self.assertEqual(retriever._scope_fallback_stage, "expanded_tag_roots")
        self.assertEqual(retriever._scope_fallback_reason, "no_passages")
        self.assertEqual(retriever._scope_fallback_attempts, 1)

    def test_tier2_global_fallback_only_discovers_new_roots(self):
        from .scope import SourceScope
        retriever = self.retriever()
        retriever.scope.bind(["3851"])
        retriever._tag_candidate_ids = []

        def rebind(*args, **kwargs):
            retriever.scope = SourceScope()
            retriever.scope.bind(["3852"], fallback=True)
            retriever.scope.rebound = True
            return True

        with override_settings(AI_LAB_SCOPE_FALLBACK_GLOBAL=True), \
                patch.object(retriever, "_rebind_scope", side_effect=rebind) as rebind_mock:
            self.assertTrue(retriever._maybe_scope_fallback(
                "condition", "general", "treatment", "topic", None, "no_passages"))
        rebind_mock.assert_called_once()
        self.assertEqual(retriever._scope_fallback_stage, "global_root_discovery")
        self.assertEqual(retriever._scope_fallback_global_roots, ["3852"])
        self.assertEqual(retriever._scope_fallback_attempts, 1)

    def test_requirement_gap_does_not_use_global_tier_by_default(self):
        retriever = self.retriever()
        retriever.scope.bind(["3851"])
        retriever._tag_candidate_ids = []
        with override_settings(AI_LAB_SCOPE_FALLBACK_GLOBAL=True,
                               AI_LAB_SCOPE_FALLBACK_GAPS_GLOBAL=False), \
                patch.object(retriever, "_rebind_scope") as rebind_mock:
            self.assertFalse(retriever._maybe_scope_fallback(
                "condition", "general", "treatment", "topic", None, "uncovered:drug_regimen"))
        rebind_mock.assert_not_called()

    def test_out_of_scope_channel_chunk_is_filtered_before_selection(self):
        concept = SearchConcept.objects.create(
            generation=self.generation, source_id="scope-filter",
            topic_lists=["3851", "", "", ""])
        SearchAlias.objects.create(generation=self.generation, concept=concept,
                                   alias="scoped filter condition", weight=100)
        other = SearchChunk.objects.filter(generation=self.generation, source_id="3852").first()
        retriever = self.retriever()
        retriever.generation.embedding_ready = True
        with patch.object(retriever, "semantic_scores",
                          return_value=({other.pk: 0.99}, {"requests": 0})), \
                patch.object(retriever, "lexical_ids", return_value=([], [])):
            passages, audit = retriever.search("scoped filter condition", intent="treatment")
        self.assertTrue(all(p.article_id in retriever.scope.ids for p in passages))
        self.assertNotIn("3852", {p.article_id for p in passages})
        self.assertGreaterEqual(audit["scope_filtered_candidates"], 1)
        self.assertTrue(audit["lexical_scoped"])

    def test_followup_cannot_reopen_global_search_or_reinterpret_the_roots(self):
        concept=SearchConcept.objects.create(generation=self.generation,source_id="scope",topic_lists=["3851","","",""])
        SearchAlias.objects.create(generation=self.generation,concept=concept,alias="scoped synonym",weight=100)
        retriever=self.retriever()
        retriever.search("scoped synonym",intent="dose")
        with patch.object(retriever,"catalog_ids",side_effect=AssertionError("Do not reselect roots")), \
                patch.object(retriever,"semantic_ids",side_effect=AssertionError("Do not repeat paid semantic search")):
            passages,audit=retriever.search("adult reference unrelated condition",intent="dose")
        self.assertTrue(all(p.article_id=="3851" for p in passages))
        self.assertEqual(audit["scope"]["roots"],["3851"])
        self.assertEqual(audit["scope"]["global_followup_searches"],0)

    @override_settings(AI_LAB_SOURCE_CONTEXT_START_ARTICLES=1)
    def test_named_condition_outweighs_generic_intent_words_in_root_titles(self):
        self.write_article("3851",fixtures.html(),title="ConditionY treatment")
        self.write_article("3852",fixtures.html(),title="Emergency sequence initial actions in another condition")
        self.build_reference(force=True)
        call_command("build_hybrid_index",stdout=StringIO())
        self.generation=RetrievalGeneration.objects.latest("created_at")
        from apps.ai_lab.question_profile import validate
        profile=validate({"kind":"disease_question","focus":"ConditionY emergency care",
            "objectives":["emergency_care"],"conditions":[{"name":"severe ConditionY","status":"reported"}]})
        roots=self.retriever()._choose_roots(["3852","3851"],"ConditionY emergency sequence initial actions",
            "general","topic","emergency_care",profile)
        self.assertEqual(roots,["3851"])

    @override_settings(AI_LAB_SOURCE_CONTEXT_START_ARTICLES=1)
    def test_general_audience_keeps_pediatric_article_with_the_named_condition(self):
        self.write_article("3851", fixtures.html("Diagnosis", "Acute otitis media differential diagnosis source."),
            title="Acute otitis media in children: Clinical manifestations and diagnosis")
        self.write_article("3852", fixtures.html("Diagnosis", "Acute otitis media diagnosis source."),
            title="Acute otitis media in adults")
        self.build_reference(force=True)
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        from apps.ai_lab.question_profile import validate
        profile = validate({"kind": "disease_question", "focus": "Acute otitis media diagnosis",
            "objectives": ["diagnosis"], "conditions": [{"name": "otitis media", "status": "reported"}]})
        retriever = self.retriever()
        self.assertEqual(retriever._choose_roots(["3851", "3852"], "otitis media diagnosis",
            "general", "topic", "diagnosis", profile, limit=1), ["3851"])
        self.assertEqual(retriever._choose_roots(["3851", "3852"], "otitis media diagnosis",
            "adult", "topic", "diagnosis", profile, limit=1), ["3852"])

    @override_settings(AI_LAB_SOURCE_CONTEXT_START_ARTICLES=2)
    def test_each_named_entity_keeps_a_root_even_when_its_title_uses_a_synonym(self):
        self.write_article("3851",fixtures.html("Overview","Hypertension overview source paragraph."),title="Hypertension")
        self.write_article("3852",fixtures.html("Management","Hypertension management in adults source paragraph."),
            title="Hypertension: management in adults")
        self.write_article("3853",fixtures.html("Treatment","Intracerebral hemorrhage treatment source paragraph."),
            title="Intracerebral hemorrhage")
        self.add_title("3853")
        self.build_reference(force=True)
        call_command("build_hybrid_index",stdout=StringIO())
        self.generation=RetrievalGeneration.objects.latest("created_at")
        from apps.ai_lab.question_profile import validate
        profile=validate({"kind":"disease_question","focus":"hypertension in hemorrhagic stroke",
            "objectives":["treatment"],"conditions":[{"name":"hypertension","status":"reported"}]})
        retriever=self.retriever()
        # Title words alone spend every root on the hypertension chapters: the
        # stroke article's title says "hemorrhage", not "stroke".
        self.assertEqual(set(retriever._choose_roots(["3851","3852","3853"],
            "hypertension management hemorrhagic stroke","general","topic","treatment",profile)),{"3851","3852"})
        # The alias catalog's second topic list keeps the synonym-titled
        # article in the scope instead of letting one entity take both roots.
        roots=retriever._choose_roots(["3851","3852","3853"],
            "hypertension management hemorrhagic stroke","general","topic","treatment",profile,
            groups=[["3853"],["3851","3852"]])
        self.assertIn("3853",roots)
        self.assertEqual(len(roots),2)

    @override_settings(AI_LAB_INITIAL_SEARCH_FALLBACK=False)
    def test_an_empty_initial_scope_never_falls_back_on_a_later_query(self):
        retriever=self.retriever()
        first,_=retriever.search("no matching tagging")
        with patch.object(retriever,"catalog_ids",side_effect=AssertionError("Initial selection is already complete")), \
                patch.object(retriever,"semantic_ids",side_effect=AssertionError("No paid embedding on an empty scope")):
            second,_=retriever.search("nocturnal enuresis")
        self.assertEqual(first,[])
        self.assertEqual(second,[])

    def test_initial_fallback_is_scoped_after_its_first_result(self):
        retriever=self.retriever()
        first,audit=retriever.search("nocturnal enuresis",audience="pediatric",intent="dose")
        self.assertTrue(first)
        self.assertTrue(audit["scope"]["initial_fallback"])
        with patch.object(retriever,"_choose_roots",side_effect=AssertionError("No repeated corpus selection")):
            second,_=retriever.search("additional regimen",audience="pediatric",intent="dose")
        self.assertTrue(all(p.article_id in retriever.scope.ids for p in second))

    def test_revoked_article_access_never_exposes_a_passage(self):
        def permission(request, feature, **kwargs):
            if kwargs.get("item"):
                raise PlatformAPIError("Denied", status_code=402)
        with patch("apps.ai_retrieval.retrieval.require_feature", side_effect=permission):
            passages, audit = self.retriever().search("nocturnal enuresis")
        self.assertEqual(passages, [])

    def test_changed_source_is_rejected_before_issuing_any_embedding(self):
        retriever = self.retriever()
        self.write_article("3851", fixtures.html(text=fixtures.TEXT + " Changed source."))
        with patch("apps.ai_retrieval.embeddings.embed") as paid:
            with self.assertRaisesMessage(ProviderError, "REFERENCE_INDEX_STALE"):
                retriever.search("nocturnal enuresis")
        paid.assert_not_called()

    def test_one_long_tagged_section_cannot_crowd_out_another_articles_relevant_evidence(self):
        text="Original source qualification and detail. " * 75
        body='<div id="topicText"><p class="headingAnchor" id="H1"><span class="h1">Adverse Reactions (Significant)</span></p>'
        body+=''.join(f'<p>{n}: {text}</p>' for n in range(40))+'</div>'
        self.write_article("3852",body,title="First reference")
        self.write_article("3851",fixtures.html("Adverse Reactions",fixtures.TEXT),title="Second reference")
        self.build_reference(force=True)
        call_command("build_hybrid_index",stdout=StringIO())
        self.generation=RetrievalGeneration.objects.latest("created_at")
        concept=SearchConcept.objects.create(generation=self.generation,source_id="alias",topic_lists=["3852,3851","","",""])
        SearchAlias.objects.create(generation=self.generation,concept=concept,alias="unusual synonym",weight=10)
        passages,audit=self.retriever().search("unusual synonym",intent="adverse_effects")
        self.assertIn("3851",{p.article_id for p in passages})

    def test_long_generic_intent_tag_cannot_override_the_named_drug_tag(self):
        for alias, identifier in [("ibuprofen","3851"),("adverse effects","3852")]:
            concept=SearchConcept.objects.create(generation=self.generation,source_id=alias,topic_lists=[identifier,"","",""])
            SearchAlias.objects.create(generation=self.generation,concept=concept,alias=alias,weight=10)
        _,audit=self.retriever().search("ibuprofen adverse effects",lookup_kind="drug",intent="adverse_effects")
        # The named drug tag chooses the scope; the generic "adverse effects"
        # tag must not take it over. This fixture article does not contain the
        # query words, so no paragraph can be returned -- the scope is the
        # behaviour under test.
        self.assertEqual(audit["scope"]["roots"],["3851"])

    def test_case_tags_include_both_drug_and_disease_even_if_the_short_query_names_only_one(self):
        from apps.ai_lab.test_question_profile import profile
        for alias, identifier in [("nitroglycerin","3851"),("myocardial infarction","3852")]:
            concept=SearchConcept.objects.create(generation=self.generation,source_id=alias,topic_lists=[identifier,"","",""])
            SearchAlias.objects.create(generation=self.generation,concept=concept,alias=alias,weight=10)
        retriever=self.retriever()
        identifiers=retriever.catalog_ids("nitroglycerin precautions","general","contraindications","topic",profile())
        self.assertEqual(identifiers,["3852","3851"])
        # Without a typed relationship, preserve the canonical single-tag route.
        self.assertEqual(retriever.catalog_ids("nitroglycerin precautions","general","contraindications"),["3851"])

    def test_excluded_condition_is_not_used_as_a_positive_case_tag(self):
        from apps.ai_lab.test_question_profile import profile
        concept=SearchConcept.objects.create(generation=self.generation,source_id="excluded",topic_lists=["3852","","",""])
        SearchAlias.objects.create(generation=self.generation,concept=concept,alias="pulmonary embolism",weight=10)
        value=profile(conditions=[{"name":"pulmonary embolism","status":"excluded"}])
        self.assertEqual(self.retriever().catalog_ids("nitroglycerin precautions","general",question_profile=value),[])

    def test_default_drug_lookup_uses_the_canonical_monograph_and_explicit_children_keep_theirs(self):
        for identifier,title in [("3851","Fixturemed: Drug information"),("3852","Fixturemed: Pediatric drug information")]:
            self.write_article(identifier,fixtures.html("Adverse Reactions",
                "Fixturemed has original adverse reactions and important source qualifications for this population."),title=title)
        self.build_reference(force=True)
        call_command("build_hybrid_index",stdout=StringIO())
        self.generation=RetrievalGeneration.objects.latest("created_at")
        ordinary,_=self.retriever().search("Fixturemed adverse effects",lookup_kind="drug",intent="adverse_effects")
        pediatric,_=self.retriever().search("Fixturemed adverse effects",lookup_kind="drug",intent="adverse_effects",audience="pediatric")
        self.assertTrue(ordinary)
        self.assertTrue(pediatric)
        self.assertEqual({p.article_id for p in ordinary},{"3851"})
        self.assertEqual(pediatric[0].article_id,"3852")

    @override_settings(AI_LAB_TAG_SCOPED_SEARCH=True, AI_LAB_INITIAL_SEARCH_FALLBACK=False)
    def test_exact_drug_monograph_survives_wrong_tags_and_separate_formulations(self):
        titles = {"3851": "Sirolimus (conventional): Drug information",
                  "3852": "Tacrolimus (systemic): Drug information",
                  "3853": "Sirolimus (topical): Drug information",
                  "3854": "Sirolimus (conventional): Pediatric drug information"}
        for identifier, title in titles.items():
            if identifier in {"3853", "3854"}:
                self.add_title(identifier)
            self.write_article(identifier, fixtures.html("Use: Labeled indications",
                "The original monograph describes this medication and its labeled indications."), title=title)
        self.build_reference(force=True)
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        concept = SearchConcept.objects.create(generation=self.generation, source_id="wrong-tag",
                                               topic_lists=["3853", "", "", ""])
        SearchAlias.objects.create(generation=self.generation, concept=concept, alias="sirolimus", weight=10)
        self.assertEqual(self.retriever().catalog_ids("sirolimus", "general", lookup_kind="drug"), ["3853"])
        for name, audience, identifier in [("sirolimus", "general", "3851"), ("tacrolimus", "adult", "3852"),
                                          ("sirolimus", "pediatric", "3854")]:
            with self.subTest(name=name, audience=audience):
                retriever = self.retriever()
                with patch.object(retriever, "semantic_ids", side_effect=AssertionError("unexpected embedding")):
                    passages, audit = retriever.search(name, audience=audience, lookup_kind="drug")
                self.assertEqual(audit["scope"]["roots"], [identifier])
                self.assertTrue(passages)
                self.assertEqual({p.title for p in passages if not p.media}, {titles[identifier]})

    def test_regimen_enrichment_only_reads_a_source_named_medicine_for_the_same_population(self):
        self.write_article("3851",fixtures.html("Summary and Recommendations",
            "For pediatric ConditionY management we suggest Fixturemed with these original source qualifications."),title="Condition reference")
        body='<div id="topicText"><p class="headingAnchor" id="H1"><span class="h1">Dosing: Adult</span></p>'
        body+='<p>ConditionY in adults: oral 999 mg daily, with the original source qualifications.</p>'
        body+='<p class="headingAnchor" id="H2"><span class="h1">Dosing: Pediatric</span></p>'
        body+='<p>ConditionY in children: oral 10 mg daily, with the original source qualifications.</p></div>'
        self.write_article("3852",body,title="Fixturemed: Drug information")
        self.add_title("3853")
        self.write_article("3853",fixtures.html("Dosing: Pediatric",
            "ConditionY in children: oral 777 mg daily, with the original source qualifications."),title="Differentmed: Drug information")
        self.build_reference(force=True)
        call_command("build_hybrid_index",stdout=StringIO())
        self.generation=RetrievalGeneration.objects.latest("created_at")
        core=list(SearchChunk.objects.filter(generation=self.generation,source_id="3851"))
        supplementary=self.retriever().regimen_supplements(core,"ConditionY treatment","pediatric","treatment")
        self.assertTrue(supplementary)
        self.assertEqual({row.source_id for row in supplementary},{"3852"})
        self.assertTrue(all(row.audience=="pediatric" for row in supplementary))
        self.assertTrue(any("10 mg" in row.text for row in supplementary))
        self.assertFalse(any("999" in row.text or "777" in row.text for row in supplementary))
        core[0].text="No medicine is named in this original source paragraph."
        self.assertEqual(self.retriever().regimen_supplements(core,"ConditionY treatment","pediatric","treatment"),[])

    def test_failed_regimen_candidate_does_not_reserve_source_link_capacity(self):
        self.write_article("3851",fixtures.html("First-line treatment",
            "We recommend Fixturemed for ConditionY with the original restrictions."),title="ConditionY treatment")
        self.write_article("3852",fixtures.html("Dosing: Adult",
            "ConditionY: oral 10 mg daily with source-defined qualifications."),title="Fixturemed: Drug information")
        self.build_reference(force=True)
        call_command("build_hybrid_index",stdout=StringIO())
        self.generation=RetrievalGeneration.objects.latest("created_at")
        retriever=self.retriever()
        retriever.scope.bind(["3851"])
        core=list(SearchChunk.objects.filter(generation=self.generation,source_id="3851"))
        self.assertEqual(retriever.regimen_supplements(core,"unmatched condition dosing","adult","drug_therapy"),[])
        self.assertEqual(retriever.scope.related,{})

    def test_short_indication_and_route_labels_lead_to_the_adjacent_dose_and_remain_verifiable(self):
        from apps.ai_lab import response_cache, hybrid_agent, evaluation
        self.write_article("3851",fixtures.html("Summary and Recommendations",
            "For pediatric ConditionY management we suggest Fixturemed with these original source qualifications."),title="Condition reference")
        body='<div id="topicText"><p class="headingAnchor" id="H1"><span class="h1">Dosing: Pediatric</span></p>'
        body+='<p>ConditionY:</p><p>Note: the formulation restrictions for ConditionY in children must be observed.</p>'
        body+='<p>Oral:</p><p>Children: initial 10 mg once daily, with the original source qualifiers.</p></div>'
        self.write_article("3852",body,title="Fixturemed: Drug information")
        self.build_reference(force=True)
        call_command("build_hybrid_index",stdout=StringIO())
        self.generation=RetrievalGeneration.objects.latest("created_at")
        retriever=self.retriever()
        core=list(SearchChunk.objects.filter(generation=self.generation,source_id="3851"))
        supplements=retriever.regimen_supplements(core,"ConditionY treatment","pediatric","treatment")
        dose_chunks=[row for row in supplements if "10 mg" in row.text]
        self.assertTrue(dose_chunks)
        passage=next(p for p in retriever.passages(dose_chunks) if "10 mg" in p.text)
        self.assertNotIn("ConditionY",passage.text)
        self.assertEqual([label["quote"] for label in passage.context],["ConditionY:","Oral:"])
        item=hybrid_agent._citation(passage)
        result={"parts":[{"question_fa":"پرسش دوز", "queries":["ConditionY"], "status":"answered","items":[item]}]}
        lookup=response_cache.Lookup("fixture",retriever.stamp,self.generation.source_generation)
        self.assertEqual(response_cache.validate(result,lookup),["3852"])
        source_evidence = evaluation.SourceEvidence()
        self.assertTrue(source_evidence.citation_valid(item))
        item["context"][0]["quote"]="Different condition:"
        self.assertIsNone(response_cache.validate(result,lookup))
        self.assertFalse(source_evidence.citation_valid(item))

    def test_model_generation_clone_preserves_source_context_and_copies_no_vectors_or_reservations(self):
        original=list(SearchChunk.objects.filter(generation=self.generation).order_by('source_id','ordinal'))
        from .models import ReferenceMedia,IndexedArticle
        ReferenceMedia.objects.create(generation=self.generation,source_id=original[0].source_id,
            content_hash=original[0].content_hash,media_key="um-"+"d"*32,kind="table",
            article_title=original[0].title,title="Source table",search_text="Source table",evidence_text="Original cells")
        IndexedArticle.objects.filter(generation=self.generation,source_id=original[0].source_id).update(media_built=True)
        self.generation.embedding_tokens_reserved=999
        self.generation.pending_embedding_inputs=['previous-request']
        self.generation.save(update_fields=['embedding_tokens_reserved','pending_embedding_inputs'])
        clone=indexing.clone_generation(self.generation)
        copied=list(SearchChunk.objects.filter(generation=clone).order_by('source_id','ordinal'))
        self.assertEqual(len(copied),len(original))
        for first,second in zip(original,copied):
            self.assertNotEqual(first.pk,second.pk)
            self.assertEqual((first.text,first.block_ids,first.input_hash,first.heading_path),
                             (second.text,second.block_ids,second.input_hash,second.heading_path))
        self.assertEqual(clone.embedding_profile,{})
        self.assertFalse(clone.embedding_ready)
        self.assertEqual(clone.embedding_tokens_reserved,0)
        self.assertEqual(clone.pending_embedding_inputs,[])
        self.assertEqual(ReferenceMedia.objects.get(generation=clone).evidence_text,"Original cells")
        self.assertTrue(IndexedArticle.objects.get(generation=clone,source_id=original[0].source_id).media_built)
        self.generation.refresh_from_db()
        self.assertEqual(self.generation.embedding_tokens_reserved,999)

    @override_settings(AI_LAB_TAG_SCOPED_SEARCH=True, AI_LAB_INITIAL_SEARCH_FALLBACK=True,
                       AI_LAB_SOURCE_CONTEXT_START_ARTICLES=1, AI_LAB_HYBRID_TOP_K=1)
    def test_disease_treatment_can_recover_a_primary_topic_missing_from_the_tag(self):
        from apps.ai_lab.question_profile import validate

        self.write_article("3851", fixtures.html("Nerve blocks", "An interventional procedure for herpes zoster."),
                           title="Nerve blocks for herpes zoster")
        self.write_article("3852", fixtures.html("Treatment in pregnancy",
                           "Herpes zoster treatment in pregnancy: original population-specific source paragraph."),
                           title="Treatment of herpes zoster")
        self.build_reference(force=True)
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        tag = SearchConcept.objects.create(generation=self.generation, source_id="zoster", topic_lists=["3851", "", "", ""])
        SearchAlias.objects.create(generation=self.generation, concept=tag, alias="herpes zoster", weight=100)
        profile = validate({"kind": "disease_question", "focus": "Treatment of herpes zoster during pregnancy",
                            "objectives": ["drug_therapy"], "constraints": ["pregnancy"],
                            "conditions": [{"name": "herpes zoster", "status": "reported"}]})
        query = "herpes zoster treatment pregnancy"
        retriever = self.retriever()
        retriever.generation.embedding_ready = True
        with patch.object(retriever, "semantic_ids", return_value=([], {"requests": 0})) as semantic:
            passages, audit = retriever.search(query, question="دارودرمانی زونا در بارداری",
                                               intent="drug_therapy", question_profile=profile)
        semantic.assert_called_once_with(query, "general")
        # The tag missed the right article; the global shortlist recovered it
        # alongside the tagged article instead of replacing one with the other.
        self.assertIn("3852", audit["scope"]["roots"])
        self.assertTrue(any("population-specific" in p.text for p in passages))
        roots = retriever._choose_roots(["3852", "3851"], "herpes zoster nerve blocks", "general",
                                         "topic", "drug_therapy", profile)
        self.assertEqual(roots, ["3851"])

    def test_condition_concept_topics_links_exact_search_alias(self):
        from apps.ai_lab.question_profile import validate
        concept = SearchConcept.objects.create(
            generation=self.generation, source_id="focal-concept",
            topic_lists=["3851,3852", "", "", ""])
        SearchAlias.objects.create(generation=self.generation, concept=concept,
                                   alias="focal seizures", weight=100)
        profile = validate({"kind": "disease_question", "objectives": ["treatment"],
            "focus": "focal seizures treatment", "regimen_requested": True,
            "conditions": [{"name": "focal seizures", "status": "reported"}],
            "medications": [], "findings": [], "constraints": [], "care_setting": "general"})
        self.assertEqual(self.retriever().condition_concept_topics(profile, "general")[:2],
                         ["3851", "3852"])

    def test_generic_alias_never_resolves_an_unmatched_tag_query(self):
        concept = SearchConcept.objects.create(
            generation=self.generation, source_id="generic-adult",
            topic_lists=["3851", "", "", ""])
        SearchAlias.objects.create(generation=self.generation, concept=concept,
                                   alias="adult", weight=100)
        ids, groups = self.retriever().tag_topic_ids(
            ["adult focal onset seizures"], "adult")
        self.assertNotIn("3851", ids)
        self.assertEqual(groups, [[]])

    def test_condition_tag_topics_trust_a_synonym_titled_article(self):
        from apps.ai_lab.question_profile import validate
        from .retrieval import condition_tag_ids
        self.write_article("3851", fixtures.html("Summary and Recommendations",
            "Focal seizure treatment from the source."),
            title="Initial treatment of epilepsy in adults")
        self.write_article("3852", fixtures.html("Summary and Recommendations",
            "Lupus nephritis treatment source."),
            title="Lupus nephritis: Initial and subsequent therapy for focal or diffuse lupus nephritis")
        self.build_reference(force=True)
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        profile = validate({"kind": "disease_question", "objectives": ["drug_therapy"],
            "focus": "focal seizures treatment", "regimen_requested": True,
            "conditions": [{"name": "focal seizures", "status": "reported"}],
            "medications": [], "findings": [], "constraints": [], "care_setting": "general"})
        tags = ["focal seizures"]
        groups = [["3851"]]
        roots = self.retriever()._choose_roots(
            ["3852", "3851"], "adult focal seizure treatment", "adult", "topic",
            "drug_therapy", profile, limit=1, tag_order={"3851": 0},
            trusted_tag_ids=condition_tag_ids(tags, groups, profile))
        self.assertEqual(roots, ["3851"])

    def test_pediatric_audience_does_not_require_a_literal_child_title(self):
        from apps.ai_lab.question_profile import validate
        self.write_article("3851", fixtures.html("Treatment", "Febrile seizure source."),
                           title="Febrile seizures: Treatment and prognosis")
        self.write_article("3852", fixtures.html("Treatment", "Fever source."),
                           title="Fever in infants and children: Management")
        self.build_reference(force=True)
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        profile = validate({"kind": "clinical_scenario", "objectives": ["emergency_care", "treatment"],
            "focus": "first febrile seizure in a child", "regimen_requested": False,
            "conditions": [{"name": "febrile seizure", "status": "possible"}],
            "medications": [], "findings": [], "constraints": ["child"], "care_setting": "emergency"})
        roots = self.retriever()._choose_roots(
            ["3851", "3852"], "first febrile seizure management", "pediatric", "topic",
            "treatment", profile, limit=1, tag_order={"3851": 0, "3852": 1},
            trusted_tag_ids={"3851", "3852"})
        self.assertEqual(roots, ["3851"])

    def test_trusted_synonym_title_beats_unrequested_pregnancy_context(self):
        from apps.ai_lab.question_profile import validate
        self.write_article("3851", fixtures.html("Acute management",
            "Kidney stones acute management source."),
            title="Kidney stones in adults: Diagnosis and acute management of suspected nephrolithiasis")
        self.write_article("3852", fixtures.html("Pregnancy",
            "Kidney stones during pregnancy source."),
            title="Kidney stones in adults: Kidney stones during pregnancy")
        self.build_reference(force=True)
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        profile = validate({"kind": "disease_question", "objectives": ["treatment"],
            "focus": "Adult renal colic analgesic selection", "regimen_requested": True,
            "conditions": [{"name": "renal colic", "status": "reported"}],
            "medications": [], "findings": [], "constraints": [], "care_setting": "general"})
        roots = self.retriever()._choose_roots(
            ["3852", "3851"], "Adult renal colic analgesic selection", "adult", "topic",
            "treatment", profile, limit=1, tag_order={"3852": 0, "3851": 1},
            trusted_tag_ids={"3851", "3852"})
        self.assertEqual(roots, ["3851"])

    def test_joint_condition_article_is_preferred_for_multi_condition_question(self):
        from apps.ai_lab.question_profile import validate
        self.write_article("3851", fixtures.html("Beta blockers", "Asthma caution source."),
                           title="Treatment of hypertension in asthma and COPD")
        self.write_article("3852", fixtures.html("Treatment", "Hypertension source."),
                           title="Treatment of hypertension in adults")
        self.build_reference(force=True)
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        profile = validate({"kind": "drug_disease", "objectives": ["treatment"],
            "focus": "hypertension medication in asthma", "regimen_requested": True,
            "conditions": [{"name": "asthma", "status": "reported"},
                           {"name": "hypertension", "status": "reported"}],
            "medications": [], "findings": [], "constraints": [], "care_setting": "general"})
        roots = self.retriever()._choose_roots(
            ["3852", "3851"], "hypertension treatment in asthma", "general", "topic",
            "treatment", profile, limit=1, tag_order={"3852": 0, "3851": 1})
        self.assertEqual(roots, ["3851"])

    def test_patient_handout_does_not_become_a_clinical_root(self):
        from apps.ai_lab.question_profile import validate
        self.write_article("3851", fixtures.html("Treatment", "Patient handout source."),
                           title="Patient education: Hypertension (The Basics)")
        self.write_article("3852", fixtures.html("Treatment", "Clinical treatment source."),
                           title="Treatment of hypertension in adults")
        self.build_reference(force=True)
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        profile = validate({"kind": "disease_question", "objectives": ["treatment"],
            "focus": "hypertension treatment", "regimen_requested": True,
            "conditions": [{"name": "hypertension", "status": "reported"}],
            "medications": [], "findings": [], "constraints": [], "care_setting": "general"})
        roots = self.retriever()._choose_roots(
            ["3851", "3852"], "hypertension treatment", "general", "topic",
            "treatment", profile, limit=1, tag_order={"3851": 0, "3852": 1},
            trusted_tag_ids={"3851", "3852"})
        self.assertEqual(roots, ["3852"])

    def test_suspected_condition_scope_rejects_generic_word_overlap(self):
        from apps.ai_lab.question_profile import validate
        self.write_article("3851", fixtures.html("Summary and Recommendations",
            "For bacterial meningitis, start empiric antibiotics immediately."),
            title="Clinical features and diagnosis of acute bacterial meningitis in adults")
        self.write_article("3852", fixtures.html("Summary and Recommendations",
            "For bacterial vaginosis, metronidazole is recommended."),
            title="Bacterial vaginosis: Initial treatment")
        self.write_article("3853", fixtures.html("Summary and Recommendations",
            "For suspected sepsis, start broad-spectrum antibiotics."),
            title="Evaluation and management of suspected sepsis and septic shock in adults")
        self.build_reference(force=True)
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        profile = validate({"kind": "clinical_scenario",
            "objectives": ["emergency_care", "diagnosis", "treatment"],
            "focus": "Initial evaluation and treatment for suspected bacterial meningitis",
            "regimen_requested": False,
            "conditions": [{"name": "suspected bacterial meningitis", "status": "possible"}],
            "medications": [], "findings": [], "constraints": [], "care_setting": "emergency"})
        roots = self.retriever()._choose_roots(
            ["3852", "3853", "3851"],
            "Adult suspected bacterial meningitis evaluation treatment",
            "adult", "topic", "emergency_care", profile, limit=1)
        self.assertEqual(roots, ["3851"])

    def test_a_synonym_titled_article_outside_the_tag_is_still_retrieved(self):
        self.write_article("3851", fixtures.html("Overview", "Hypertension overview source paragraph."),
                           title="Hypertension")
        self.write_article("3852", fixtures.html("Treatment",
                           "Hemorrhagic stroke treatment and blood pressure management source paragraph."),
                           title="Intracerebral hemorrhage")
        self.build_reference(force=True)
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        tag = SearchConcept.objects.create(generation=self.generation, source_id="htn", topic_lists=["3851", "", "", ""])
        SearchAlias.objects.create(generation=self.generation, concept=tag, alias="hypertension", weight=100)
        passages, audit = self.retriever().search("hypertension hemorrhagic stroke treatment", intent="treatment")
        # The alias only lists the hypertension chapter, and the correct
        # article's title says "hemorrhage", not "stroke". The global shortlist
        # must still reach it instead of searching three hypertension roots.
        self.assertIn("3852", audit["scope"]["roots"])
        self.assertIn("3852", {p.article_id for p in passages})

    def test_read_articles_returns_paragraphs_from_the_chosen_candidate_only(self):
        self.write_article("3852", fixtures.html("Monitoring",
                           "ConditionY monitoring interval is original source content."), title="Monitoring reference")
        self.build_reference(force=True)
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        passages = self.retriever().read_articles(["3852"], "ConditionY monitoring",
                                                  question="پایش ConditionY")
        self.assertTrue(passages)
        self.assertEqual({p.article_id for p in passages}, {"3852"})

    def test_the_vector_query_can_be_cleaned_without_changing_the_lexical_query(self):
        retriever = self.retriever()
        retriever.scope.bind(["3851"])
        retriever.generation.embedding_ready = True
        with patch.object(retriever, "semantic_ids", return_value=([], {"requests": 0})) as semantic, \
                patch.object(retriever, "lexical_ids", return_value=([], [])) as lexical:
            retriever.search("rheumatoid arthritis treatment medications",
                             semantic_query="rheumatoid arthritis", intent="treatment")
        semantic.assert_called_once_with("rheumatoid arthritis", "general")
        self.assertEqual(lexical.call_args.args[0], "rheumatoid arthritis treatment medications")

    def test_monograph_with_biosimilar_qualifier_is_found_and_the_whole_list_section_reaches_evidence(self):
        body = ('<div id="topicText">'
            '<p class="headingAnchor" id="H1"><span class="h1">Use: Labeled Indications</span></p>'
            '<p>Crohn disease, moderately to severely active: Treatment of moderate to severe Crohn disease.</p>'
            '<p>Rheumatoid arthritis: Treatment of moderate to severe rheumatoid arthritis.</p>'
            '<p>Plaque psoriasis: Treatment of chronic plaque psoriasis.</p>'
            '<p>Ulcerative colitis: Treatment of moderately to severely active ulcerative colitis.</p>'
            '</div>')
        self.write_article("3851", body, title="Adalimumab (including biosimilars): Drug information")
        self.write_article("3852", fixtures.html("Use: Labeled Indications",
            "Rheumatoid arthritis: treatment of rheumatoid arthritis with methotrexate."),
            title="Methotrexate: Drug information")
        self.build_reference(force=True)
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        profile = {"kind": "drug_question", "objectives": ["indications"],
                   "focus": "all indications of adalimumab", "regimen_requested": False,
                   "conditions": [], "medications": ["adalimumab"], "findings": [], "constraints": [],
                   "care_setting": "general"}
        retriever = self.retriever()
        with patch.object(retriever, "semantic_ids", return_value=([], {"requests": 0})):
            passages, audit = retriever.search("adalimumab indications",
                question="تمام اندیکاسیون‌های آدالیموماب چیست", intent="indications",
                lookup_kind="drug", question_profile=profile)
        self.assertEqual(audit["scope"]["roots"], ["3851"])
        self.assertEqual({passage.article_id for passage in passages}, {"3851"})
        texts = " ".join(passage.text for passage in passages)
        for expected in ("Crohn disease", "Rheumatoid arthritis", "Plaque psoriasis", "Ulcerative colitis"):
            self.assertIn(expected, texts)

    def test_adjacent_paragraphs_of_a_matched_paragraph_enter_evidence(self):
        body = ('<div id="topicText">'
            '<p class="headingAnchor" id="H1"><span class="h1">Unfamiliar heading</span></p>'
            '<p>Opening paragraph of the section with enough content to be indexed and retrieved.</p>'
            '<p>The matched answer paragraph with enough content to be indexed and retrieved.</p>'
            '<p>The following paragraph continues the same answer with enough content to be indexed.</p>'
            '<p>The last paragraph completes the list with enough content to be indexed exactly.</p>'
            '</div>')
        self.write_article("3851", body, title="Condition reference")
        self.build_reference(force=True)
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        rows = list(ReferenceParagraph.objects.filter(article__source_id="3851",
            article__generation_id=self.generation.source_generation).order_by("ordinal"))
        retriever = self.retriever()
        seed = retriever._passages_from_rows([rows[1]])[0]
        passages, audit = retriever.expand_evidence_sections(
            [seed], question="این مورد چیست؟", query="matched answer paragraph", intent="general")
        texts = " ".join(passage.text for passage in passages)
        self.assertIn("Opening paragraph", texts)
        self.assertIn("following paragraph", texts)
        self.assertIn("last paragraph", texts)
        self.assertGreaterEqual(audit["neighbor_passages"], 3)
        self.assertTrue(audit["enabled"])

    def test_title_stems_match_inflected_clinical_words(self):
        from .retrieval import _title_stem
        self.assertEqual(_title_stem("hypertension"), _title_stem("hypertensive"))
        self.assertEqual(_title_stem("emergency"), _title_stem("emergencies"))
        self.assertEqual(_title_stem("hemorrhage"), _title_stem("hemorrhagic"))
        self.assertEqual(_title_stem("disease"), _title_stem("diseases"))

    def test_a_whole_requested_section_is_added_to_a_selected_paragraph(self):
        body = ('<div id="topicText">'
            '<p class="headingAnchor" id="H1"><span class="h1">Use: Labeled Indications</span></p>'
            '<p>Crohn disease: treatment of moderately to severely active Crohn disease.</p>'
            '<p>Rheumatoid arthritis: treatment of active rheumatoid arthritis.</p>'
            '<p>Plaque psoriasis: treatment of chronic plaque psoriasis.</p>'
            '</div>')
        self.write_article("3851", body, title="Fixturemed: Drug information")
        self.build_reference(force=True)
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        rows = list(ReferenceParagraph.objects.filter(article__source_id="3851",
            article__generation_id=self.generation.source_generation).order_by("ordinal"))
        retriever = self.retriever()
        seed = retriever._passages_from_rows([rows[0]])[0]
        passages, audit = retriever.expand_evidence_sections(
            [seed], question="تمام اندیکاسیون‌های دارو چیست؟", query="Fixturemed indications",
            intent="indications", lookup_kind="drug")
        texts = " ".join(passage.text for passage in passages)
        for expected in ("Crohn disease", "Rheumatoid arthritis", "Plaque psoriasis"):
            self.assertIn(expected, texts)
        self.assertEqual(audit["full_sections"], 1, audit)

    def test_a_drug_named_without_a_dose_gets_its_monograph_dosing_paragraph(self):
        from .retrieval import drug_name_catalog
        body = ('<div id="topicText">'
            '<p class="headingAnchor" id="H1"><span class="h1">Treatment</span></p>'
            '<p>We recommend Labetalol or Nicardipine for hypertensive emergency. '
            'Nicardipine 5 mg/hour IV is an alternative.</p>'
            '</div>')
        dosing = ('<div id="topicText">'
            '<p class="headingAnchor" id="H1"><span class="h1">Dosing: Adult</span></p>'
            '<p>Hypertensive emergency: Labetalol 10 to 20 mg IV every 10 minutes.</p>'
            '</div>')
        self.write_article("3851", body, title="Hypertensive emergency")
        self.write_article("3853", dosing, title="Labetalol: Drug information")
        self.add_title("3853")
        self.build_reference(force=True)
        drug_name_catalog.cache_clear()
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        rows = list(ReferenceParagraph.objects.filter(article__source_id="3851",
            article__generation_id=self.generation.source_generation).order_by("ordinal"))
        retriever = self.retriever()
        seed = retriever._passages_from_rows([rows[0]])[0]
        passages, audit = retriever.complete_mentioned_drugs(
            [seed], question="درمان فشار خون اورژانسی", query="hypertensive emergency treatment",
            intent="treatment")
        texts = " ".join(passage.text for passage in passages)
        self.assertIn("10 to 20 mg IV", texts)
        self.assertIn("labetalol", audit["drugs"])
        self.assertGreaterEqual(audit["added_passages"], 1)
        # A paragraph that already states the dose is left untouched.
        covered_seed = seed.__class__(**{**seed.__dict__, "text": "Hypertensive emergency: Labetalol 10 to 20 mg IV."})
        unchanged, covered = retriever.complete_mentioned_drugs(
            [covered_seed], question="درمان فشار خون اورژانسی", query="hypertensive emergency treatment",
            intent="treatment")
        self.assertEqual(len(unchanged), 1)
        self.assertEqual(covered["drugs"], [])
        self.assertEqual(covered["covered"], ["labetalol"])

    def test_a_drug_named_in_a_mention_gets_the_asked_monograph_aspect(self):
        from .retrieval import drug_name_catalog
        body = ('<div id="topicText">'
            '<p class="headingAnchor" id="H1"><span class="h1">Treatment</span></p>'
            '<p>We recommend Labetalol as first-line therapy for hypertensive emergency.</p>'
            '</div>')
        monograph = ('<div id="topicText">'
            '<p class="headingAnchor" id="H1"><span class="h1">Dosing: Adult</span></p>'
            '<p>Hypertensive emergency: Labetalol 10 to 20 mg IV every 10 minutes.</p>'
            '<p class="headingAnchor" id="H2"><span class="h1">Adverse Reactions</span></p>'
            '<p>Bradycardia and bronchospasm are important adverse effects of Labetalol.</p>'
            '<p class="headingAnchor" id="H3"><span class="h1">Use: Labeled Indications</span></p>'
            '<p>Hypertensive emergency: treatment of severe hypertension.</p>'
            '</div>')
        self.write_article("3851", body, title="Hypertensive emergency")
        self.write_article("3853", monograph, title="Labetalol: Drug information")
        self.add_title("3853")
        self.build_reference(force=True)
        drug_name_catalog.cache_clear()
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        rows = list(ReferenceParagraph.objects.filter(article__source_id="3851",
            article__generation_id=self.generation.source_generation).order_by("ordinal"))
        retriever = self.retriever()
        seed = retriever._passages_from_rows([rows[0]])[0]
        passages, audit = retriever.complete_mentioned_drugs(
            [seed], question="عوارض لابتالول چیست", query="labetalol adverse effects",
            intent="adverse_effects", question_profile={"objectives": ["adverse_effects"]})
        texts = " ".join(passage.text for passage in passages)
        self.assertIn("Bradycardia and bronchospasm", texts)
        self.assertNotIn("10 to 20 mg IV", texts)
        self.assertIn("adverse_effects", audit["aspects"])

    def test_drug_fact_completion_is_skipped_for_a_diagnostic_question(self):
        body = ('<div id="topicText">'
            '<p class="headingAnchor" id="H1"><span class="h1">Differential diagnosis</span></p>'
            '<p>Acute otitis media is distinguished from allergic rhinitis and sinusitis.</p>'
            '</div>')
        self.write_article("3851", body, title="Acute otitis media")
        self.write_article("3853", fixtures.html("Dosing: Adult", "Acute otitis media: Amoxicillin 500 mg every 8 hours."),
            title="Amoxicillin: Drug information")
        self.add_title("3853")
        from .retrieval import drug_name_catalog
        self.build_reference(force=True)
        drug_name_catalog.cache_clear()
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        rows = list(ReferenceParagraph.objects.filter(article__source_id="3851",
            article__generation_id=self.generation.source_generation).order_by("ordinal"))
        retriever = self.retriever()
        seed = retriever._passages_from_rows([rows[0]])[0]
        passages, audit = retriever.complete_mentioned_drugs(
            [seed], question="تشخیص افتراقی اوتیت چیست", query="otitis media differential diagnosis",
            intent="diagnosis", question_profile={"objectives": ["diagnosis", "differential"]})
        self.assertEqual(len(passages), 1)
        self.assertEqual(audit.get("skipped"), "non_drug_aspect")
        self.assertEqual(audit.get("drugs"), [])

    @override_settings(AI_LAB_SECTION_EXPANSION_ENABLED=False, AI_LAB_DRUG_FACT_COMPLETION_ENABLED=False)
    def test_evidence_completion_can_be_disabled(self):
        passages, audit = self.retriever().search("nocturnal enuresis", intent="dose")
        self.assertTrue(passages)
        self.assertFalse(audit["drug_fact_completion"]["enabled"])
        self.assertFalse(audit["section_expansion"]["enabled"])


class MonographIndicationBlockTests(SimpleTestCase):
    def test_combined_indication_rows_split_into_real_blocks(self):
        from types import SimpleNamespace
        from . import monograph_facts
        rows = [
            SimpleNamespace(section_id=1, ordinal=0,
                            text="Generalized anxiety disorder: Oral: Note: Do not initiate therapy."),
            SimpleNamespace(section_id=1, ordinal=1,
                            text="ER besylate: Initial: 112.5 mg once daily."),
            SimpleNamespace(section_id=1, ordinal=2,
                            text="Major depressive disorder (unipolar): Oral: Note: Do not initiate therapy."),
            SimpleNamespace(section_id=1, ordinal=3,
                            text="ER hydrochloride: Initial: 37.5 to 75 mg once daily."),
        ]
        self.assertEqual(monograph_facts.indication_label(rows[2].text),
                         "Major depressive disorder (unipolar):")
        blocks = monograph_facts.split_blocks(rows)
        self.assertEqual(len(blocks), 2)
        chosen, meta = monograph_facts.select_rows(
            rows, context="severe major depressive disorder antidepressant venlafaxine",
            title="Major depressive disorder in adults: Initial treatment with antidepressants", limit=4)
        self.assertTrue(chosen and chosen[0].text.startswith("Major depressive disorder"))
        self.assertIn("Major depressive", meta.get("label", ""))

class DrugPriorityTests(SimpleTestCase):
    def test_recommended_first_line_drug_outranks_a_later_line_mention(self):
        from types import SimpleNamespace
        from . import regimens
        first = SimpleNamespace(heading_path=("Summary and Recommendations",), section="", article_id="1")
        later = SimpleNamespace(heading_path=("Treatment-resistant depression",), section="", article_id="2")
        self.assertGreater(
            regimens.drug_priority(False, first, "We recommend venlafaxine.", root_order={"1": 0, "2": 1}),
            regimens.drug_priority(False, later, "Consider ketamine.", root_order={"1": 0, "2": 1}))
        self.assertTrue(regimens.later_line_requested("درمان افسردگی مقاوم"))
        self.assertFalse(regimens.later_line_requested("دارودرمانی افسردگی اساسی شدید"))


class TagRootRelevanceTests(SimpleTestCase):
    def test_suspicion_qualifier_is_not_a_condition_discriminator(self):
        from . import regimens
        from .retrieval import _primary_condition_core, _profile_text
        profile = {"conditions": [{"name": "possible bacterial meningitis", "status": "possible"}],
                   "constraints": [], "focus": "Initial evaluation for suspected bacterial meningitis"}
        self.assertEqual(_primary_condition_core(profile), frozenset({"bacterial", "meningiti"}))
        self.assertTrue(regimens.condition_matches(
            "suspected bacterial meningitis",
            "Clinical features and diagnosis of acute bacterial meningitis in adults"))
        self.assertFalse(regimens.condition_matches(
            "suspected bacterial meningitis",
            "Bacterial vaginosis: Initial treatment"))
        # The same rule applies to every suspicion/rule-out wording, not only
        # the meningitis example.
        for condition, title in [
            ("suspected sepsis", "Sepsis: Initial management in adults"),
            ("rule out pulmonary embolism", "Pulmonary embolism: Epidemiology and pathogenesis"),
            ("probable acute ischemic stroke", "Acute ischemic stroke: Initial approach"),
            ("suspected myocardial infarction", "Management of acute myocardial infarction"),
        ]:
            with self.subTest(condition=condition):
                self.assertTrue(regimens.condition_matches(condition, title))

    def test_unrequested_subtype_and_guideline_titles_are_rejected(self):
        from .retrieval import _primary_condition_core, _profile_text, _title_conflicts_with_profile
        profile = {"conditions": [{"name": "hypertension in pregnancy", "status": "reported"}],
                   "constraints": ["pregnancy"], "focus": "Hypertension treatment during pregnancy"}
        text = _profile_text(profile, "treatment of hypertension in pregnancy")
        context = {"pregnancy"}
        self.assertEqual(_primary_condition_core(profile), frozenset({"hypertens"}))
        self.assertTrue(_title_conflicts_with_profile(
            "Pulmonary hypertension with congenital heart disease: Pregnancy and contraception", text, context))
        self.assertTrue(_title_conflicts_with_profile(
            "Society guideline links: Hypertensive disorders of pregnancy", text, context))
        self.assertFalse(_title_conflicts_with_profile(
            "Treatment of hypertension in pregnant and postpartum patients", text, context))
        self.assertFalse(_title_conflicts_with_profile(
            "Chronic hypertension in pregnancy: Prenatal and postpartum care", text, context))
