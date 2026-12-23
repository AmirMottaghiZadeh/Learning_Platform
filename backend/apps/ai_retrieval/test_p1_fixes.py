"""Regression tests for the P1 hierarchical-vector fixes.

Covers generalized section/title regexes, structural unrequested disease
qualifiers and condition-path scoring, subtree caps/floor and per-article
guarantee, catalog concept union + title token matching + Persian/English
synonyms, profile/intent-aware article candidates and softened preferred-root
rank, and primary/modifier condition consumption.
"""
from types import SimpleNamespace

from django.test import SimpleTestCase

from apps.ai_lab import lexical, question_profile as profiles
from . import hierarchy, regimens


def _section(pk, heading, path=None, *, ordinal=None, parent_id=None, hierarchy_known=True):
    path = tuple(path) if path is not None else (heading,)
    return SimpleNamespace(
        pk=pk, ordinal=ordinal if ordinal is not None else pk,
        heading=heading, heading_path=path, parent_id=parent_id,
        hierarchy_known=hierarchy_known,
    )


class P1GeneralizedRegexAndQualifierTests(SimpleTestCase):
    def test_dosing_and_primary_therapy_regexes_cover_general_therapy_wording(self):
        for heading in (
            "Initial therapy", "First-line therapy", "Choosing initial therapy",
            "Selection of therapy", "Monotherapy", "Antiseizure medications",
            "Antiepileptic drugs", "Antidepressant therapy", "SSRI selection",
            "SNRI therapy",
        ):
            with self.subTest(heading=heading):
                self.assertTrue(hierarchy.DOSING_SECTION.search(heading), heading)
        for heading in (
            "Initial therapy", "First-line therapy", "Choosing initial",
            "Selection", "Monotherapy", "Antiseizure", "Antiepileptic",
            "Antidepressants", "SSRI", "SNRI",
        ):
            with self.subTest(heading=heading):
                self.assertTrue(hierarchy.DOSING_HIGH_PRIORITY.search(heading), heading)
        for title in (
            "Major depressive disorder: Initial treatment",
            "Seizures: Choosing initial therapy",
            "Focal seizures: First-line therapy",
            "Treatment selection in epilepsy",
        ):
            with self.subTest(title=title):
                self.assertTrue(hierarchy.PRIMARY_THERAPY_TITLE.search(title), title)

    def test_structural_qualifier_penalty_is_not_diabetes_specific(self):
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "focal seizure drug therapy",
            "regimen_requested": True,
            "conditions": [{"name": "focal seizures", "status": "reported"}],
        })
        self.assertEqual(
            hierarchy.unwanted_title_penalty(
                "Focal seizures: Treatment", "focal seizure treatment", profile,
                intent="drug_therapy",
            ),
            0,
        )
        for title in (
            "Treatment of focal seizures in patients with brain tumors",
            "Focal seizures in adults with chronic kidney disease: Treatment",
            "Diabetic ketoacidosis in pregnancy",
        ):
            with self.subTest(title=title):
                self.assertGreater(
                    hierarchy.unwanted_title_penalty(
                        title, "focal seizure treatment", profile, intent="drug_therapy",
                    ),
                    0,
                )
        # When the qualifier is actually requested, there is no penalty.
        requested_profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "treatment of focal seizures in patients with brain tumors",
            "regimen_requested": True,
            "conditions": [
                {"name": "focal seizures", "status": "reported"},
                {"name": "brain tumors", "status": "reported"},
            ],
        })
        self.assertEqual(
            hierarchy.unwanted_title_penalty(
                "Treatment of focal seizures in patients with brain tumors",
                "focal seizure treatment brain tumors", requested_profile,
                intent="drug_therapy",
            ),
            0,
        )

    def test_primary_focal_seizure_article_outranks_brain_tumor_qualifier(self):
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "focal seizure drug therapy",
            "regimen_requested": True,
            "conditions": [{"name": "focal seizures", "status": "reported"}],
        })
        context = lexical.search_context(
            "focal seizure treatment", ["focal seizure treatment"],
            intent="drug_therapy", question_profile=profile,
        )
        primary = SimpleNamespace(source_id="4101", title="Focal seizures: Treatment")
        qualifier = SimpleNamespace(
            source_id="4102",
            title="Focal seizures in patients with brain tumors: Treatment",
        )
        ranked = hierarchy.rank_articles(
            [qualifier, primary], "focal seizure treatment",
            context=context, profile=profile, intent="drug_therapy", limit=10,
        )
        self.assertEqual([row.source_id for row in ranked], ["4101", "4102"])

    def test_section_condition_match_bonus_and_qualifier_penalty(self):
        profile = profiles.validate({
            "kind": "disease_question",
            "objectives": ["drug_therapy"],
            "focus": "focal seizure drug therapy",
            "regimen_requested": True,
            "conditions": [{"name": "focal seizures", "status": "reported"}],
        })
        query = "focal seizure treatment"
        context = lexical.search_context(
            query, [query], intent="drug_therapy", question_profile=profile,
        )
        article = SimpleNamespace(pk=99, source_id="4103", title="Focal seizures: Treatment")
        matched = _section(1, "Focal seizures", ordinal=1)
        unrelated = _section(2, "Brain tumors", ordinal=2)
        plain = _section(3, "Overview", ordinal=3)
        scored, _by_id, _children = hierarchy.score_article_sections(
            article, [matched, unrelated, plain], query, context=context,
            profile=profile, audience="general", intent="drug_therapy",
        )
        scores = {sid: value for value, sid in scored}
        self.assertGreater(scores[1], scores[3], scores)
        self.assertGreater(scores[3], scores[2], scores)
        self.assertGreaterEqual(scores[1] - scores[3], 10.0)
        self.assertGreaterEqual(scores[3] - scores[2], 4.0)
