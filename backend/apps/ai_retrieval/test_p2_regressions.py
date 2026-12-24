"""P2: environment verification and real regression traces for the two reference examples.

Covers:
1. P2 environment alignment (TOP_K=0, CANDIDATES=0, MAX_CHUNKS=0, SHORTLIST=16,
   HIERARCHY=48) and the no-cost ``diagnose_smart_search --check-config`` check.
2. Real indexed fixtures for focal-seizure drug therapy and initial
   antidepressant selection in major depressive disorder, asserting the full
   scope -> hierarchy -> evidence trace even when drug monographs rank higher
   by raw cosine similarity.
"""
from io import StringIO
import json
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import uuid

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase, override_settings

from apps.ai_lab import question_profile as profiles
from apps.ai_lab import lexical
from apps.ai_lab import test_reference_index as fixtures
from apps.ai_lab.models import ReferenceArticle, ReferenceParagraph
from .models import ReferenceMedia, RetrievalGeneration, SearchChunk
from .retrieval import HybridRetriever


def _body(*sections):
    """Build UpToDate-like heading html with real h1/h2/h3 nesting.

    A paragraph that already looks like markup (for example a ``<table>``) is
    appended verbatim so a test can place a real merged-cell table under a
    heading.
    """
    parts = ['<div id="topicText">']
    for anchor, level, heading, paragraphs in sections:
        parts.append(
            f'<p class="headingAnchor" id="{anchor}"><span class="h{level}">{heading}</span></p>'
        )
        for paragraph in paragraphs:
            if paragraph.lstrip().startswith("<"):
                parts.append(paragraph)
            else:
                parts.append(f"<p>{paragraph}</p>")
    parts.append("</div>")
    return "".join(parts)


def _outline(*tree):
    """Render nested ``outlineHtml`` links for heading anchors.

    The source outline is what gives each heading its real parent/child path;
    without it the fixture sections would all be siblings.
    """
    def render(nodes):
        if not nodes:
            return ""
        parts = ["<ul>"]
        for anchor, heading, children in nodes:
            parts.append(
                f'<li><a id="outline-link-{anchor}">{heading}</a>{render(children)}</li>'
            )
        parts.append("</ul>")
        return "".join(parts)
    return render(tree)


class P2EnvironmentConfigTests(TestCase):
    databases = "__all__"

    def test_p2_runtime_defaults_and_env_example_are_aligned(self):
        self.assertEqual(settings.AI_LAB_HYBRID_TOP_K, 0)
        self.assertEqual(settings.AI_LAB_HYBRID_CANDIDATES, 0)
        self.assertEqual(settings.AI_LAB_HYBRID_MAX_CHUNKS_PER_ARTICLE, 0)
        self.assertEqual(settings.AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES, 16)
        self.assertEqual(settings.AI_LAB_HIERARCHY_ARTICLES, 8)
        self.assertEqual(settings.AI_LAB_HIERARCHY_MIN_TITLE_SCORE, 50.0)
        self.assertEqual(settings.AI_LAB_HIERARCHY_MAX_SUBTREES_PER_ARTICLE, 3)
        self.assertEqual(settings.AI_LAB_HIERARCHY_MAX_TOTAL_SUBTREES, 24)
        self.assertEqual(settings.AI_LAB_HYBRID_MAX_SEARCH_ROUNDS, 1)
        self.assertAlmostEqual(settings.AI_LAB_HYBRID_MIN_SIMILARITY, 0.25)
        self.assertEqual(settings.AI_LAB_WRITER_MAX_TOKENS, 4096)
        text = (Path(settings.BASE_DIR) / ".env.example").read_text()
        for expected in [
            "AI_LAB_HYBRID_TOP_K=0",
            "AI_LAB_HYBRID_CANDIDATES=0",
            "AI_LAB_HYBRID_MAX_CHUNKS_PER_ARTICLE=0",
            "AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES=16",
            "AI_LAB_HIERARCHY_ARTICLES=8",
            "AI_LAB_HIERARCHY_MIN_TITLE_SCORE=50",
            "AI_LAB_HIERARCHY_MAX_SUBTREES_PER_ARTICLE=3",
            "AI_LAB_HIERARCHY_MAX_TOTAL_SUBTREES=24",
            "AI_LAB_HYBRID_MAX_SEARCH_ROUNDS=1",
            "AI_LAB_HYBRID_MIN_SIMILARITY=0.25",
            "AI_LAB_WRITER_MAX_TOKENS=4096",
        ]:
            self.assertIn(expected, text)

    def test_check_config_passes_without_paid_requests_and_reports_p2_fields(self):
        output = StringIO()
        call_command("diagnose_smart_search", check_config=True, stdout=output)
        text = output.getvalue()
        self.assertIn("P2 CONFIG CHECK", text)
        self.assertIn("OK: all P2 environment settings match", text)
        for name in (
            "top_k = 0", "candidates = 0", "max_chunks_per_article = 0",
            "shortlist_articles = 16", "hierarchy_articles = 8",
            "hierarchy_min_title_score = 50.0",
            "hierarchy_max_subtrees_per_article = 3",
            "hierarchy_max_total_subtrees = 24",
            "min_similarity = 0.25", "writer_max_tokens = 4096",
        ):
            self.assertIn(name, text)

    @override_settings(
        AI_LAB_HYBRID_TOP_K=8,
        AI_LAB_HYBRID_CANDIDATES=50,
        AI_LAB_HYBRID_MAX_CHUNKS_PER_ARTICLE=4,
        AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES=8,
        AI_LAB_HIERARCHY_ARTICLES=16,
    )
    def test_check_config_reports_legacy_caps_and_exits_nonzero(self):
        output = StringIO()
        with self.assertRaises(CommandError) as caught:
            call_command("diagnose_smart_search", check_config=True, stdout=output)
        self.assertEqual(str(caught.exception), "CONFIG_MISMATCH")
        text = output.getvalue()
        for name in (
            "AI_LAB_HYBRID_TOP_K=8",
            "AI_LAB_HYBRID_CANDIDATES=50",
            "AI_LAB_HYBRID_MAX_CHUNKS_PER_ARTICLE=4",
            "AI_LAB_SOURCE_CONTEXT_SHORTLIST_ARTICLES=8",
            "AI_LAB_HIERARCHY_ARTICLES=16",
        ):
            self.assertIn(name, text)


class P2RealExampleRegressionTests(TestCase):
    databases = "__all__"
    setUp_source = fixtures.ReferenceIndexTests.setUp
    write_article = fixtures.ReferenceIndexTests.write_article
    add_title = fixtures.ReferenceIndexTests.add_title
    build_reference = fixtures.ReferenceIndexTests.build

    def setUp(self):
        self.setUp_source()
        # Reference example 1: focal seizure drug therapy.
        self._article(
            "5101", "Seizures and epilepsy in adults: Treatment",
            _body(
                ("E1", 1, "Pharmacotherapy", [
                    "Pharmacotherapy is the mainstay of treatment for focal seizures in adults. "
                    "Initial therapy is selected by seizure type, age, sex, and comorbidities.",
                ]),
                ("E2", 2, "Initial therapy", [
                    "We recommend lamotrigine or levetiracetam as initial monotherapy for most adults "
                    "with focal seizures. Start lamotrigine 25 mg once daily for two weeks, then "
                    "increase slowly; levetiracetam can be started at 500 mg twice daily.",
                ]),
                ("E3", 3, "Titration", [
                    "Titrate lamotrigine by 25 to 50 mg per week to a target maintenance dose of "
                    "100 to 200 mg daily. Reassess seizure control and adverse effects after each titration step.",
                ]),
                ("E4", 2, "Alternatives", [
                    "Oxcarbazepine and carbamazepine are alternative initial agents for focal seizures, "
                    "but they interact with many drugs and may worsen some generalized seizure types.",
                ]),
            ),
        )
        self._article(
            "5102", "Oxcarbazepine: Drug information",
            _body(
                ("O1", 1, "Dosing: Adult", [
                    "Focal seizures: Initial dose 300 mg twice daily; increase by 600 mg/day at weekly "
                    "intervals. Usual maintenance dose: 1200 to 2400 mg/day in two divided doses.",
                ]),
                ("O2", 2, "Dose adjustments", [
                    "Renal impairment: reduce dose by 50% if creatinine clearance is less than 30 mL/minute.",
                ]),
            ),
        )
        self._article(
            "5103", "Seizures in patients with primary and metastatic brain tumors: Treatment",
            _body(
                ("B1", 1, "Initial therapy", [
                    "For focal seizures in patients with primary or metastatic brain tumors, "
                    "levetiracetam 500 mg twice daily is frequently preferred because of fewer drug interactions.",
                ]),
                ("B2", 2, "Titration", [
                    "Adjust levetiracetam by 500 mg twice daily according to seizure control and renal function.",
                ]),
            ),
        )
        # Reference example 2: initial antidepressant selection in major depression.
        self._article(
            "5201", "Major depressive disorder in adults: Initial treatment with antidepressants",
            _body(
                ("D1", 1, "Choosing an antidepressant", [
                    "Select an initial antidepressant for major depressive disorder based on symptom "
                    "profile, comorbid conditions, prior response, and adverse effect profile.",
                ]),
                ("D2", 2, "Initial therapy", [
                    "For most adults with moderate to severe major depressive disorder, we recommend an "
                    "SSRI (such as sertraline or escitalopram) or a serotonin-norepinephrine reuptake "
                    "inhibitor as initial therapy.",
                ]),
                ("D3", 3, "Dosing", [
                    "Sertraline is started at 50 mg once daily and increased as tolerated to a target "
                    "dose of 100 to 200 mg daily. Escitalopram is started at 10 mg once daily and "
                    "titrated to 20 mg daily.",
                ]),
                ("D4", 2, "Special populations", [
                    "In older adults, start sertraline at 25 mg daily and titrate slowly. Avoid "
                    "paroxetine because of anticholinergic effects.",
                ]),
            ),
        )
        self._article(
            "5202", "Selecting a specific antidepressant",
            _body(
                ("S1", 1, "Selection factors", [
                    "Specific antidepressant selection considers prior treatment response, tolerability, "
                    "drug interactions, and patient preference.",
                ]),
                ("S2", 2, "First-line options", [
                    "Sertraline, escitalopram, fluoxetine, and venlafaxine are first-line options for "
                    "initial antidepressant therapy.",
                ]),
            ),
        )
        self._article(
            "5203", "Sertraline: Drug information",
            _body(
                ("T1", 1, "Dosing: Adult", [
                    "Major depressive disorder: Initial 50 mg once daily; increase by 25 to 50 mg at "
                    "weekly intervals. Usual dose: 100 to 200 mg once daily.",
                ]),
                ("T2", 2, "Important warnings", [
                    "Monitor for serotonin syndrome and increased suicidal ideation during initial therapy.",
                ]),
            ),
        )
        self.build_reference()
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        self.generation.embedding_ready = True
        self.generation.save(update_fields=["embedding_ready"])
        self.request = SimpleNamespace(
            user=SimpleNamespace(pk=f"p2-{uuid.uuid4().hex}", is_authenticated=True, is_staff=True),
        )

    def _article(self, identifier, title, body):
        self.add_title(identifier)
        self.write_article(identifier, body, title=title)

    def _search(self, query, profile, source_scores, *, intent="drug_therapy"):
        retriever = HybridRetriever(self.request, generation=self.generation)
        scores = {}
        for chunk in SearchChunk.objects.filter(generation=self.generation):
            if chunk.source_id in source_scores:
                scores[chunk.pk] = source_scores[chunk.source_id]
        captured = {}

        def fake_scores(queries, audience, *, source_ids=None, min_similarity=None):
            captured["queries"] = list(queries)
            captured["source_ids"] = source_ids
            return dict(scores), {"queries": len(queries), "requests": 0}

        with patch.object(retriever, "semantic_scores", side_effect=fake_scores):
            passages, audit = retriever.search(
                query, intent=intent, question_profile=profile, question=query,
            )
        return retriever, passages, audit, captured

    def _assert_trace(self, passages, audit, *, expected_article, expected_texts,
                      preferred_path_terms):
        scope = audit["scope"]
        self.assertIn(expected_article, scope["roots"])
        self.assertLessEqual(len(scope["roots"]), 16)

        hierarchy = audit["hierarchy"]
        self.assertTrue(hierarchy["enabled"])
        self.assertLessEqual(hierarchy["articles"], 48)
        selected = [item for item in hierarchy["selected"] if item["article_id"] == expected_article]
        self.assertTrue(selected, hierarchy["selected"])
        selected_path = " > ".join(selected[0]["path"])
        self.assertTrue(
            any(term.lower() in selected_path.lower() for term in preferred_path_terms),
            selected_path,
        )

        focus = audit["evidence_focus"]
        self.assertTrue(focus["enabled"])
        self.assertEqual(focus["mode"], "vector")
        self.assertTrue(focus["per_article_threshold"])
        # The correct article must survive a high-scoring distractor that
        # would have raised the old global threshold above its similarit(ies).
        joined = "\n".join(p.text for p in passages if p.article_id == expected_article)
        for text in expected_texts:
            self.assertIn(text, joined)
        global_distractor_best = settings.AI_LAB_HYBRID_MIN_SIMILARITY
        self.assertLessEqual(focus["similarity_threshold"], max(global_distractor_best, 0.56 * 0.7 + 1e-4))

        return {
            "scope_roots": scope["roots"],
            "hierarchy_selected": hierarchy["selected"],
            "focus": focus,
            "writer_articles": sorted({p.article_id for p in passages}),
            "correct_article_passages": sum(1 for p in passages if p.article_id == expected_article),
        }

    def test_real_example_focal_seizure_scope_hierarchy_evidence_trace(self):
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy", "dose"],
            "focus": "focal seizure drug therapy",
            "regimen_requested": True,
            "conditions": [{"name": "focal seizures", "status": "reported"}],
        })
        _, passages, audit, captured = self._search(
            "focal seizure drug therapy treatment", profile,
            # Distractor monographs have much higher cosine similarity.
            {"5101": 0.56, "5102": 0.91, "5103": 0.88},
        )
        self.assertIsNone(captured["source_ids"])  # first topic search is global
        trace = self._assert_trace(
            passages, audit,
            expected_article="5101",
            expected_texts=[
                "We recommend lamotrigine or levetiracetam as initial monotherapy",
                "Titrate lamotrigine by 25 to 50 mg per week",
                "target maintenance dose of 100 to 200 mg daily",
            ],
            preferred_path_terms=["Initial therapy", "Titration", "Pharmacotherapy"],
        )
        self.assertEqual(trace["writer_articles"][0], "5101")
        self.assertLess(trace["focus"]["similarity_threshold"], 0.91 * 0.7)

    def test_real_example_major_depression_scope_hierarchy_evidence_trace(self):
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy", "dose"],
            "focus": "initial antidepressant selection in major depressive disorder",
            "regimen_requested": True,
            "conditions": [{"name": "major depressive disorder", "status": "reported"}],
        })
        _, passages, audit, captured = self._search(
            "initial antidepressant selection major depressive disorder", profile,
            # The drug monograph outranks the management article by cosine.
            {"5201": 0.55, "5202": 0.54, "5203": 0.91},
        )
        self.assertIsNone(captured["source_ids"])
        trace = self._assert_trace(
            passages, audit,
            expected_article="5201",
            expected_texts=[
                "we recommend an SSRI (such as sertraline or escitalopram)",
                "Sertraline is started at 50 mg once daily",
                "Escitalopram is started at 10 mg once daily",
            ],
            preferred_path_terms=["Initial therapy", "Choosing an antidepressant", "Dosing"],
        )
        self.assertEqual(trace["writer_articles"][0], "5201")
        self.assertLess(trace["focus"]["similarity_threshold"], 0.91 * 0.7)

    def test_check_config_report_is_json_serializable_without_paid_calls(self):
        output = StringIO()
        call_command("diagnose_smart_search", check_config=True, json=True, stdout=output)
        body = output.getvalue()
        payload = json.loads(body[body.index('{\n  "question"'):])
        self.assertTrue(payload["config"]["ok"])
        self.assertEqual(payload["config"]["issues"], [])
        self.assertEqual(payload["runtime"]["shortlist_articles"], 16)
        self.assertEqual(payload["runtime"]["hierarchy_articles"], 8)


class P2FirstLineDoseSweepRegressionTests(TestCase):
    """First-line antidepressant monographs must survive the dose-sweep budget.

    The article's recommendation sentence names escitalopram and sertraline as
    first-line options; a separate paragraph lists ten alternatives that rank
    higher by cosine similarity, and a "Special populations" paragraph contains
    a lower older-adult sertraline dose.  The older-adult dose must not count as
    coverage of the routine adult regimen, and the alternatives must not starve
    the first-line monographs out of the dose sweep or the focus stage.
    """
    databases = "__all__"
    setUp_source = fixtures.ReferenceIndexTests.setUp
    write_article = fixtures.ReferenceIndexTests.write_article
    add_title = fixtures.ReferenceIndexTests.add_title
    build_reference = fixtures.ReferenceIndexTests.build

    ALTERNATIVES = (
        "Bupropion", "Mirtazapine", "Vortioxetine", "Vilazodone", "Venlafaxine",
        "Duloxetine", "Fluvoxamine", "Desvenlafaxine", "Levomilnacipran", "Amitriptyline",
    )

    def setUp(self):
        self.setUp_source()
        self._article(
            "5401", "Major depressive disorder in adults: Initial treatment with antidepressants",
            _body(
                ("D1", 1, "Choosing an antidepressant", [
                    "Select an initial antidepressant for major depressive disorder based on symptom "
                    "profile, comorbid conditions, prior response, and adverse effect profile.",
                ]),
                ("D2", 2, "Initial therapy", [
                    "For most adults with moderate to severe major depressive disorder, SSRIs "
                    "(such as escitalopram or sertraline) are first-line options alongside a "
                    "serotonin-norepinephrine reuptake inhibitor.",
                ]),
                ("D3", 2, "Special populations", [
                    "In older adults, start sertraline at 25 mg daily and titrate slowly. Avoid "
                    "paroxetine because of anticholinergic effects.",
                ]),
            ),
        )
        self._article(
            "5402", "Selecting a specific antidepressant",
            _body(
                ("S1", 2, "First-line options", [
                    "Depending on symptoms and patient preference, other options include bupropion, "
                    "mirtazapine, vortioxetine, vilazodone, venlafaxine, duloxetine, fluvoxamine, "
                    "desvenlafaxine, levomilnacipran, and amitriptyline. Tricyclic antidepressants "
                    "and monoamine oxidase inhibitors are usually more limited for initial treatment.",
                ]),
            ),
        )
        self._article(
            "5403", "Sertraline: Drug information",
            _body(
                ("T1", 1, "Dosing: Adult", [
                    "Major depressive disorder:",
                    "Oral: Initial 50 mg once daily; increase by 25 to 50 mg at weekly intervals. "
                    "Usual dose: 100 to 200 mg once daily.",
                ]),
                ("T2", 2, "Important warnings", [
                    "Monitor for serotonin syndrome and increased suicidal ideation during initial therapy.",
                ]),
            ),
        )
        self._article(
            "5404", "Escitalopram: Drug information",
            _body(
                ("E1", 1, "Dosing: Adult", [
                    "Major depressive disorder:",
                    "Oral: Initial 10 mg once daily; after one week may increase to 20 mg once daily. "
                    "Usual dose: 10 to 20 mg once daily.",
                ]),
                ("E2", 2, "Important warnings", [
                    "Monitor QT prolongation risk.",
                ]),
            ),
        )
        for index, drug in enumerate(self.ALTERNATIVES):
            self._article(
                str(5410 + index), drug + ": Drug information",
                _body(
                    ("X1", 1, "Dosing: Adult", [
                        "Major depressive disorder:",
                        f"Oral: Initial {25 + index * 10} mg once daily; titrate to the usual dose.",
                    ]),
                ),
            )
        self.build_reference()
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        self.generation.embedding_ready = True
        self.generation.save(update_fields=["embedding_ready"])
        self.request = SimpleNamespace(
            user=SimpleNamespace(pk=f"p2-dose-{uuid.uuid4().hex}", is_authenticated=True, is_staff=True),
        )

    def _article(self, identifier, title, body):
        self.add_title(identifier)
        self.write_article(identifier, body, title=title)

    @override_settings(AI_LAB_SOURCE_CONTEXT_DOSE_DRUGS=8)
    def test_first_line_monographs_are_not_starved_by_listed_alternatives(self):
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy", "dose"],
            "focus": "initial antidepressant selection in major depressive disorder",
            "regimen_requested": True,
            "conditions": [{"name": "major depressive disorder", "status": "reported"}],
        })
        query = "initial antidepressant selection major depressive disorder"
        retriever = HybridRetriever(self.request, generation=self.generation)
        scores = {}
        source_scores = {"5401": 0.55, "5402": 0.54}
        for index in range(len(self.ALTERNATIVES)):
            source_scores[str(5410 + index)] = 0.70 + index * 0.02
        for chunk in SearchChunk.objects.filter(generation=self.generation):
            if chunk.source_id in source_scores:
                scores[chunk.pk] = source_scores[chunk.source_id]

        def fake_scores(queries, audience, *, source_ids=None, min_similarity=None):
            return dict(scores), {"queries": len(queries), "requests": 0}

        with patch.object(retriever, "semantic_scores", side_effect=fake_scores):
            passages, audit = retriever.search(
                query, intent="drug_therapy", question_profile=profile, question=query,
            )

        # Sentence-level priority: the first-line sentence outranks the
        # "other options include ..." list in the same evidence.
        regimen = audit["source_context"]["regimen_drugs"]
        self.assertEqual(set(regimen[:2]), {"escitalopram", "sertraline"})
        self.assertGreaterEqual(audit["source_context"]["dose_sweep"], 2)

        # Both first-line monographs and their adult indication doses survive
        # focus and reach the final passages (their alternatives filled more
        # than the dose-sweep cap and ranked higher by cosine).
        by_article = {}
        for passage in passages:
            by_article.setdefault(passage.article_id, []).append(passage.text or "")
        self.assertIn("5403", by_article)
        self.assertIn("5404", by_article)
        self.assertIn("Initial 50 mg once daily", "\n".join(by_article["5403"]))
        self.assertIn("Initial 10 mg once daily", "\n".join(by_article["5404"]))

        # The older-adult "Special populations" dose did not count as coverage,
        # and no late monograph completion was needed for the first-line drugs.
        completion = audit["drug_fact_completion"]
        self.assertIn("sertraline", completion["covered"])
        self.assertIn("escitalopram", completion["covered"])
        self.assertEqual(completion["drugs"], [])

    @override_settings(AI_LAB_SOURCE_CONTEXT_DOSE_DRUGS=8)
    def test_first_line_question_without_dose_words_still_sweeps_starting_doses(self):
        question = "دارودرمانی اولیهٔ افسردگی اساسی"
        raw = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "initial drug therapy for major depressive disorder",
            "regimen_requested": False,
            "conditions": [{"name": "major depressive disorder", "status": "reported"}],
        })
        profile = profiles.for_question(raw, question)
        self.assertFalse(profile["regimen_requested"])
        self.assertTrue(lexical.regimen_evidence(profile))

        query = "initial antidepressant selection major depressive disorder"
        retriever = HybridRetriever(self.request, generation=self.generation)
        scores = {}
        source_scores = {"5401": 0.55, "5402": 0.54}
        for index in range(len(self.ALTERNATIVES)):
            source_scores[str(5410 + index)] = 0.70 + index * 0.02
        for chunk in SearchChunk.objects.filter(generation=self.generation):
            if chunk.source_id in source_scores:
                scores[chunk.pk] = source_scores[chunk.source_id]

        def fake_scores(queries, audience, *, source_ids=None, min_similarity=None):
            return dict(scores), {"queries": len(queries), "requests": 0}

        with patch.object(retriever, "semantic_scores", side_effect=fake_scores):
            passages, audit = retriever.search(
                query, intent="drug_therapy", question_profile=profile, question=question,
            )

        self.assertGreaterEqual(audit["source_context"]["dose_sweep"], 2)
        by_article = {}
        for passage in passages:
            by_article.setdefault(passage.article_id, []).append(passage.text or "")
        self.assertIn("Initial 50 mg once daily", "\n".join(by_article.get("5403", [])))
        self.assertIn("Initial 10 mg once daily", "\n".join(by_article.get("5404", [])))


class P2Section19SubtreeTableRegressionTests(TestCase):
    """Section 19: merged-cell tables and long prose inside the winning subtree.

    A dosing table with ``rowspan`` is indexed as row paragraphs marked
    ``complex_table`` (no retrieval number or chunk), and a paragraph longer
    than 6000 characters is marked ``too_long``.  Both used to be excluded from
    retrieval, so the hierarchy could select the right section ("Dosing") and
    still never pass its table rows to the writer.  The original table
    (``ReferenceMedia``) was not attached to the subtree either.
    """
    databases = "__all__"
    setUp_source = fixtures.ReferenceIndexTests.setUp
    write_article = fixtures.ReferenceIndexTests.write_article
    add_title = fixtures.ReferenceIndexTests.add_title
    build_reference = fixtures.ReferenceIndexTests.build

    LONG_PROSE = "Long clinical explanation about depression follow-up. " * 130

    def setUp(self):
        self.setUp_source()
        outline = _outline(
            (
                "C1", "Choosing an antidepressant", [
                    ("C2", "Initial therapy", [
                        ("C3", "Dosing", []),
                    ]),
                    ("C4", "Special populations", []),
                ],
            ),
        )
        table = (
            "<table>"
            "<tr><th>Drug</th><th>Initial dose</th><th>Usual dose</th></tr>"
            '<tr><td rowspan="2">Sertraline</td><td>50 mg once daily</td>'
            "<td>100 to 200 mg once daily</td></tr>"
            "<tr><td>25 mg once daily in older adults</td><td>Titrate slowly</td></tr>"
            "<tr><td>Escitalopram</td><td>10 mg once daily</td><td>20 mg once daily</td></tr>"
            "</table>"
        )
        self._article(
            "5501", "Major depressive disorder in adults: Initial treatment with antidepressants",
            _body(
                ("C1", 1, "Choosing an antidepressant", [
                    "Select an initial antidepressant for major depressive disorder based on symptom "
                    "profile, comorbid conditions, prior response, and adverse effect profile.",
                ]),
                ("C2", 2, "Initial therapy", [
                    "For most adults with moderate to severe major depressive disorder, we recommend an "
                    "SSRI (such as sertraline or escitalopram) as initial therapy.",
                ]),
                ("C3", 3, "Dosing", [table, self.LONG_PROSE]),
                ("C4", 2, "Special populations", [
                    "In older adults, start sertraline at 25 mg daily and titrate slowly.",
                ]),
            ),
            outline=outline,
        )
        self._article(
            "5502", "Sertraline: Drug information",
            _body(
                ("T1", 1, "Dosing: Adult", [
                    "Major depressive disorder: Initial 50 mg once daily; increase by 25 to 50 mg at "
                    "weekly intervals. Usual dose: 100 to 200 mg once daily.",
                ]),
            ),
        )
        self.build_reference()
        call_command("build_hybrid_index", stdout=StringIO())
        self.generation = RetrievalGeneration.objects.latest("created_at")
        self.generation.embedding_ready = True
        self.generation.save(update_fields=["embedding_ready"])
        self.article = ReferenceArticle.objects.get(
            generation_id=self.generation.source_generation, source_id="5501")
        self.media = ReferenceMedia.objects.create(
            generation=self.generation, source_id="5501",
            content_hash=self.article.content_hash, media_key="um-" + "5" * 32,
            kind="table", article_title=self.article.title, title="Dosing",
            caption="Sertraline and escitalopram dosing",
            search_text="Dosing sertraline escitalopram initial dose usual dose",
            evidence_text=(
                "Sertraline 50 mg once daily 100 to 200 mg once daily "
                "Escitalopram 10 mg once daily 20 mg once daily"
            ),
            audience="general", descriptor={"content_complete": True},
        )
        self.request = SimpleNamespace(
            user=SimpleNamespace(pk=f"p2-s19-{uuid.uuid4().hex}", is_authenticated=True, is_staff=True),
        )

    def _article(self, identifier, title, body, *, outline=""):
        self.add_title(identifier)
        self.write_article(identifier, body, outline=outline, title=title)

    def _profile(self):
        return profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy", "dose"],
            "focus": "initial antidepressant selection in major depressive disorder",
            "regimen_requested": True,
            "conditions": [{"name": "major depressive disorder", "status": "reported"}],
        })

    def _search(self, query, profile, source_scores):
        retriever = HybridRetriever(self.request, generation=self.generation)
        scores = {}
        for chunk in SearchChunk.objects.filter(generation=self.generation):
            if chunk.source_id in source_scores:
                scores[chunk.pk] = source_scores[chunk.source_id]

        def fake_scores(queries, audience, *, source_ids=None, min_similarity=None):
            return dict(scores), {"queries": len(queries), "requests": 0}

        with patch.object(retriever, "semantic_scores", side_effect=fake_scores):
            passages, audit = retriever.search(
                query, intent="drug_therapy", question_profile=profile, question=query,
            )
        return retriever, passages, audit

    def test_complex_dosing_table_and_long_prose_reach_scope_and_writer(self):
        from apps.ai_lab import hybrid_agent

        query = "initial antidepressant selection major depressive disorder"
        profile = self._profile()
        _, passages, audit = self._search(query, profile, {"5501": 0.55, "5502": 0.92})
        table_rows = list(ReferenceParagraph.objects.filter(
            article=self.article, exclusion_reason="complex_table").order_by("ordinal"))
        long_rows = list(ReferenceParagraph.objects.filter(
            article=self.article, exclusion_reason="too_long"))
        self.assertTrue(table_rows, "fixture table should be indexed as complex_table rows")
        self.assertTrue(long_rows, "fixture long prose should be indexed as too_long")
        self.assertTrue(all(row.retrieval_number is None for row in [*table_rows, *long_rows]))

        selected = [item for item in audit["hierarchy"]["selected"]
                    if item["article_id"] == "5501"]
        self.assertTrue(selected, audit["hierarchy"]["selected"])
        selected_paths = [" > ".join(item["path"]) for item in selected]
        self.assertTrue(
            any(term in path for path in selected_paths
                for term in ("Initial therapy", "Choosing an antidepressant", "Dosing")),
            selected_paths,
        )

        subtree = set(audit["subtree_passage_ids"])
        for row in [*table_rows, *long_rows]:
            self.assertIn("P" + str(row.pk), subtree)
        table_id = "M" + str(self.media.pk)
        self.assertIn(table_id, audit["subtree_table_ids"])

        texts = "\n".join(p.text or "" for p in passages if p.article_id == "5501")
        self.assertIn("50 mg once daily", texts)
        self.assertIn("Escitalopram", texts)
        self.assertIn(self.LONG_PROSE[:80], texts)
        table_passage = next(p for p in passages if p.id == table_id)
        self.assertIn("50 mg once daily", table_passage.text)
        self.assertIn("20 mg once daily", table_passage.text)

        # The writer ordering must keep the winning subtree ahead of a
        # high-cosine distractor monograph, not drop it behind the token cap.
        self.assertTrue(any(p.article_id == "5502" for p in passages))
        ordered = hybrid_agent.ordered_evidence(
            passages, query, set(), query, question_profile=profile,
            intent="drug_therapy", vector_scores=audit["vector_scores"],
            subtree_ids=subtree | set(audit["subtree_table_ids"]),
        )
        position = {passage.id: index for index, passage in enumerate(ordered)}
        distractor = min(position[p.id] for p in ordered if p.article_id == "5502")
        for row in table_rows:
            self.assertLess(position["P" + str(row.pk)], distractor)
        self.assertLess(position[table_id], distractor)
        self.assertLess(position["P" + str(long_rows[0].pk)], distractor)

    def test_linked_section_rows_and_source_context_admit_complex_table_and_long_prose(self):
        from apps.ai_retrieval import source_context

        retriever = HybridRetriever(self.request, generation=self.generation)
        rows = retriever._article_section_rows("5501", ["C3"]).get("C3", [])
        reasons = {row.exclusion_reason for row in rows}
        self.assertIn("complex_table", reasons)
        self.assertIn("too_long", reasons)
        self.assertTrue(all(row.retrieval_number is None
                            for row in rows if row.exclusion_reason in {"complex_table", "too_long"}))

        context = source_context.SourceContext(
            retriever, "major depressive disorder dosing", "major depressive disorder dosing",
            audience="general", intent="drug_therapy", concepts=["major depressive disorder"],
        )
        for row in rows:
            self.assertTrue(context.retrievable(row), row.exclusion_reason)
