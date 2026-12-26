"""Unit tests for the deterministic Persian layer; no snapshot or model call."""
import csv
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from apps.ai_lab import lexical, persian, question_profile
from apps.uptodate import search_concepts


def write(directory, name, header, rows):
    with (Path(directory) / name).open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


class TokensTests(SimpleTestCase):
    def test_persian_and_english_tokens_are_both_kept(self):
        self.assertEqual(lexical.tokens("دوز وارفارین Warfarin 5 mg"), ["دوز", "وارفارین", "warfarin", "mg"])

    def test_population_synonyms_survive_stop_word_removal(self):
        self.assertIn("pediatric", lexical.context_words("Acute otitis media in children: Treatment"))
        self.assertIn("pregnancy", lexical.context_words("Treatment of hypertension in pregnant patients"))

    def test_suspicion_wording_is_stripped_from_condition_labels(self):
        self.assertEqual(lexical.strip_suspicion_qualifiers("suspected bacterial meningitis"),
                         "bacterial meningitis")
        self.assertEqual(lexical.strip_suspicion_qualifiers("rule out pulmonary embolism"),
                         "pulmonary embolism")
        self.assertEqual(lexical.strip_suspicion_qualifiers("شک به مننژیت باکتریایی"),
                         "مننژیت باکتریایی")


class PersianQueryTests(SimpleTestCase):
    ANALYSIS = {"available": True, "subjects": [{"fa": "وارفارین", "en": "warfarin"}],
                "english_terms": ["warfarin", "kidney", "dosing"], "query": "warfarin kidney dosing"}

    def test_a_recognized_entity_survives_planner_paraphrase(self):
        self.assertEqual(persian.augment("vitamin k antagonist dose", self.ANALYSIS),
                         "vitamin k antagonist dose warfarin")

    def test_a_persian_planner_query_is_replaced_by_canonical_terms(self):
        self.assertEqual(persian.augment("دوز وارفارین در کلیه", self.ANALYSIS),
                         "warfarin kidney dosing")

    def test_retrieval_question_keeps_persian_facts_and_adds_source_vocabulary(self):
        question = persian.retrieval_question("وارفارین در بارداری؟", self.ANALYSIS)
        self.assertTrue(question.startswith("وارفارین در بارداری؟"))
        self.assertIn("warfarin kidney dosing", question)

    def test_an_uncertain_or_negated_entity_is_not_appended(self):
        uncertain = {"available": True, "subjects": [{"fa": "وارفارین", "en": "warfarin", "confirm": True}]}
        self.assertEqual(persian.augment("vitamin k antagonist dose", uncertain),
                         "vitamin k antagonist dose")
        negated = {"available": True, "subjects": [{"fa": "دیابت", "en": "diabetes"}]}
        self.assertEqual(persian.augment("hypertension treatment", negated, "بیمار دیابت ندارد"),
                         "hypertension treatment")
        low = {"available": True, "subjects": [{"fa": "دیابت", "en": "diabetes", "score": 0.5}]}
        self.assertEqual(persian.augment("hypertension treatment", low), "hypertension treatment")

    def test_planner_filler_is_removed_from_the_embedding_query(self):
        analysis = {"subjects": [{"fa": "آرتریت روماتوئید", "en": "rheumatoid arthritis"}]}
        query = ("rheumatoid arthritis pharmacologic treatment medications "
                 "population unspecified general population")
        self.assertEqual(persian.clinical_query(query, analysis), "rheumatoid arthritis treatment")


class CuratedLexiconCoverageTests(SimpleTestCase):
    def test_plain_otitis_alias_is_present_for_otitis_media(self):
        rows = list(csv.DictReader((Path(search_concepts.LEXICON_DIR) / "concepts_fa.csv").open(encoding="utf-8")))
        row = next(row for row in rows if row["en"] == "otitis media")
        self.assertIn("اوتیت", search_concepts.forms_of(row["fa"]))

    def test_persian_type_ordinals_match_the_digit_form(self):
        for written in ("دیابت نوع 2", "دیابت نوع ۲"):
            variants = search_concepts.phrase_variants(search_concepts.normalize(written))
            self.assertIn("دیابت نوع دوم", variants)
        self.assertIn("مرحله سوم", search_concepts.phrase_variants("مرحله 3"))

    def test_drug_therapy_is_an_intent_term(self):
        rows = list(csv.DictReader((Path(search_concepts.LEXICON_DIR) / "terms.csv").open(encoding="utf-8")))
        row = next(row for row in rows if row["key"] == "drug_therapy")
        self.assertEqual(row["role"], "intent")
        self.assertIn("دارودرمانی", search_concepts.forms_of(row["forms"]))


class ProfileContextEnrichmentTests(SimpleTestCase):
    def test_lexicon_context_is_merged_when_the_planner_omits_it(self):
        profile = {"kind": "disease_question", "constraints": [], "medications": []}
        enriched = persian.enrich_profile(profile, {"contexts": ["pregnancy"], "population": []})
        self.assertIn("pregnancy", enriched["constraints"])
        # An existing equivalent qualifier is not duplicated.
        existing = {"kind": "disease_question", "constraints": ["pregnant women"], "medications": []}
        merged = persian.enrich_profile(existing, {"contexts": ["pregnancy"], "population": []})
        self.assertEqual(merged["constraints"], ["pregnant women"])
        # The context still reaches the vector query.
        self.assertIn("pregnancy", persian.clinical_query(
            "type 2 diabetes treatment", {"subjects": []}, {"constraints": ["pregnancy"]}))


class NegationTests(SimpleTestCase):
    def test_persian_negation_after_and_before_an_entity(self):
        self.assertTrue(persian.negated("بیمار دیابت ندارد", "دیابت"))
        self.assertTrue(persian.negated("بیمار بدون دیابت است", "دیابت"))
        self.assertFalse(persian.negated("بیمار دیابت دارد", "دیابت"))
        self.assertFalse(persian.negated("بیمار فشارخون دارد", "دیابت"))


class ProfileNormalizationTests(SimpleTestCase):
    def test_ascii_names_pass_through_unchanged(self):
        self.assertEqual(persian.english_terms("myocardial infarction"), ["myocardial infarction"])
        profile = {"conditions": [{"name": "myocardial infarction", "status": "reported"}],
                   "medications": ["nitroglycerin"], "constraints": ["sublingual route"]}
        self.assertEqual(persian.normalize_profile(profile), profile)

    def test_suspicion_qualifier_is_removed_from_a_condition_name(self):
        profile = {"conditions": [
            {"name": "suspected bacterial meningitis", "status": "possible"}],
            "medications": [], "constraints": []}
        self.assertEqual(persian.normalize_profile(profile)["conditions"],
                         [{"name": "bacterial meningitis", "status": "possible"}])


class CatalogLexiconTests(SimpleTestCase):
    """The CSV lexicon must resolve through the live catalog without files on disk."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        write(self.directory.name, "concepts_fa.csv", ["fa", "en", "kind", "status", "note"], [
            ["استامینوفن", "acetaminophen", "drug", "proposed", ""],
            ["پره‌اکلامپسی", "preeclampsia", "condition", "proposed", ""],
        ])
        write(self.directory.name, "drugs_fa.csv", ["fa", "en", "key", "article_id", "method", "status"], [
            ["کومادین", "warfarin", "c:303", "", "generated", "proposed"],
        ])
        write(self.directory.name, "terms.csv", ["key", "role", "forms", "status", "note"], [
            ["pregnancy", "context", "بارداری|pregnancy", "proposed", ""],
        ])
        (Path(self.directory.name) / "common_fa.txt").write_text("", encoding="utf-8")

    def tearDown(self):
        self.directory.cleanup()

    def lexicon(self):
        queries = [("acetaminophen", "101", 100), ("preeclampsia", "202", 90),
                   ("warfarin", "303", 80), ("aspirin", "404", 70)]
        topics = {identifier: ["", "", "", ""] for _, identifier, _ in queries}
        return search_concepts.ConceptLexicon.from_catalog(
            queries, topics, {"acetaminophen", "warfarin", "aspirin"}, directory=self.directory.name)

    def test_persian_forms_resolve_to_english_concepts(self):
        lexicon = self.lexicon()
        tagging = lexicon.tag("استامینوفن در بارداری")
        keys = [span.entries[0].key for span in tagging.spans]
        self.assertIn("c:101", keys)
        self.assertIn("context:pregnancy", keys)

    def test_iranian_brand_resolves_to_its_generic(self):
        lexicon = self.lexicon()
        tagging = lexicon.tag("کومادین با آسپرین")
        self.assertEqual(tagging.spans[0].entries[0].key, "c:303")

    def test_shorthand_is_stripped_from_the_canonical_label(self):
        lexicon = search_concepts.ConceptLexicon.from_catalog(
            [("pe preeclampsia", "202", 100), ("preeclampsia", "202", 60)],
            {"202": ["", "", "", ""]}, set(), directory=self.directory.name)
        self.assertEqual(lexicon.concepts["202"].label, "preeclampsia")


class LexiconCacheTests(SimpleTestCase):
    """A rebuilt lexicon costs ~23s; a restart must load it from disk instead."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        write(self.directory.name, "concepts_fa.csv", ["fa", "en", "kind", "status", "note"], [])
        write(self.directory.name, "drugs_fa.csv", ["fa", "en", "key", "article_id", "method", "status"], [])
        write(self.directory.name, "terms.csv", ["key", "role", "forms", "status", "note"], [])
        (Path(self.directory.name) / "common_fa.txt").write_text("", encoding="utf-8")
        persian._RESOLVED.clear()
        self.addCleanup(persian._RESOLVED.clear)

    def lexicon(self):
        return search_concepts.ConceptLexicon.from_catalog(
            [("warfarin", "303", 80)], {"303": ["", "", "", ""]}, {"warfarin"},
            directory=self.directory.name)

    def test_a_built_lexicon_round_trips_through_the_disk_cache(self):
        value = self.lexicon()
        path = Path(self.directory.name) / "lexicon.pickle"
        persian._save_cached(path, value)
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        loaded = persian._load_cached(path)
        self.assertIsInstance(loaded, search_concepts.ConceptLexicon)
        self.assertEqual(loaded.concepts["303"].label, value.concepts["303"].label)

    def test_a_new_process_loads_the_cached_lexicon_without_rebuilding(self):
        value = self.lexicon()
        with override_settings(AI_LAB_LEXICON_CACHE_DIR=self.directory.name), \
                patch.object(persian.services, "snapshot_version", return_value="v1"), \
                patch.object(persian, "_build", return_value=value) as build:
            self.assertIsInstance(persian.lexicon(), search_concepts.ConceptLexicon)
            self.assertEqual(build.call_count, 1)
            # A new worker starts with an empty memory cache; the disk copy wins.
            persian._RESOLVED.clear()
            self.assertIsInstance(persian.lexicon(), search_concepts.ConceptLexicon)
            self.assertEqual(build.call_count, 1)

    def test_a_corrupt_cache_falls_back_to_a_build(self):
        value = self.lexicon()
        with override_settings(AI_LAB_LEXICON_CACHE_DIR=self.directory.name), \
                patch.object(persian.services, "snapshot_version", return_value="v1"):
            path = persian._cache_path("v1")
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"not a pickle")
            with patch.object(persian, "_build", return_value=value) as build:
                self.assertIsInstance(persian.lexicon(), search_concepts.ConceptLexicon)
                self.assertEqual(build.call_count, 1)

    def test_an_unknown_source_version_is_never_written_to_the_cache(self):
        value = self.lexicon()
        with override_settings(AI_LAB_LEXICON_CACHE_DIR=self.directory.name), \
                patch.object(persian.services, "snapshot_version", return_value=""), \
                patch.object(persian, "_build", return_value=value):
            self.assertIsInstance(persian.lexicon(), search_concepts.ConceptLexicon)
        self.assertEqual(list(Path(self.directory.name).glob("persian-lexicon-*.pickle")), [])

    def test_the_cache_keeps_only_the_newest_files(self):
        directory = Path(self.directory.name) / "cache"
        directory.mkdir()
        files = []
        for index in range(3):
            path = directory / f"persian-lexicon-{index}.pickle"
            path.write_bytes(b"x")
            os.utime(path, (1_700_000_000 + index, 1_700_000_000 + index))
            files.append(path)
        with override_settings(AI_LAB_LEXICON_CACHE_DIR=str(directory)):
            persian._prune_cached()
        self.assertEqual(sorted(path.name for path in directory.iterdir()),
                         ["persian-lexicon-1.pickle", "persian-lexicon-2.pickle"])


class AnalysisProfileMappingTests(SimpleTestCase):
    def test_lexicon_dosing_intent_maps_to_profile_objective_and_regimen(self):
        self.assertEqual(persian.analysis_objectives({"intents": ["dosing", "renal"]}),
                         ["dose", "renal_dose"])
        profile = persian.analysis_profile({
            "available": True,
            "subjects": [{"fa": "متفورمین", "en": "metformin", "kind": "drug"}],
            "intents": ["dosing"], "contexts": ["kidney"], "population": [], "query": "metformin kidney dosing",
        })
        self.assertEqual(profile["objectives"], ["dose"])
        self.assertTrue(profile["regimen_requested"])
        self.assertEqual(persian.analysis_lookup_kind(profile), "drug")
        validated = question_profile.validate(profile)
        self.assertEqual(validated["findings"], [])
        self.assertEqual(validated["care_setting"], "general")

    def test_suspicion_subjects_are_cleaned_and_redundant_generic_condition_dropped(self):
        profile = persian.analysis_profile({
            "available": True,
            "subjects": [
                {"fa": "شک به مننژیت", "en": "suspected meningitis", "kind": "condition"},
                {"fa": "مننژیت باکتریایی", "en": "bacterial meningitis", "kind": "condition"},
            ],
            "intents": ["diagnosis", "treatment"], "contexts": [], "population": [],
            "query": "suspected meningitis bacterial meningitis",
        })
        self.assertEqual(profile["conditions"],
                         [{"name": "bacterial meningitis", "status": "reported"}])

    def test_analysis_profile_caps_conditions_to_the_planner_schema_limit(self):
        subjects = [{"fa": f"بیماری {n}", "en": f"condition {n}", "kind": "condition"} for n in range(6)]
        profile = persian.analysis_profile({
            "available": True, "subjects": subjects, "intents": [], "contexts": [], "population": [],
            "query": "conditions",
        })
        self.assertEqual(len(profile["conditions"]), 4)

    def test_lookup_kind_keeps_disease_role_questions_on_the_topic_article(self):
        profile = {
            "kind": "drug_disease", "objectives": ["general"],
            "medications": ["colchicine"], "conditions": [{"name": "gout", "status": "reported"}],
            "constraints": [],
        }
        self.assertEqual(persian.analysis_lookup_kind(
            profile, question="کلشی‌سین در درمان حمله نقرس چه جایگاهی دارد؟"), "topic")
        self.assertEqual(persian.analysis_lookup_kind(
            profile, question="حداقل فاصله زمانی ایمن پس از تزریق چقدر است؟"), "drug")

    def test_update_question_detection_handles_persian_digits_and_english_months(self):
        self.assertTrue(persian.is_update_question("بر اساس شواهد آوریل ۲۰۲۶ چه تغییری رخ داده است؟"))
        self.assertTrue(persian.is_update_question("What's new in cardiovascular medicine?"))
        self.assertTrue(persian.is_update_question("گزارش کارآزمایی تصادفی‌شده جدید"))
        self.assertFalse(persian.is_update_question("دوز وانکومایسین در نارسایی کلیه چیست؟"))


class NestedTagQueryTests(SimpleTestCase):
    """A class phrase must not swallow a qualified inner condition or modifier."""

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        write(self.directory.name, "concepts_fa.csv", ["fa", "en", "kind", "status", "note"], [
            ["افسردگی", "depression", "condition", "proposed", ""],
            ["افسردگی اساسی", "major depressive disorder", "condition", "proposed", ""],
            ["دارودرمانی افسردگی", "medications for depression", "class", "proposed", ""],
            ["فشار خون بالا", "hypertension", "condition", "proposed", ""],
            ["درمان فشار خون بالا", "elevated blood pressure treatment", "condition", "proposed", ""],
        ])
        write(self.directory.name, "drugs_fa.csv", ["fa", "en", "key", "article_id", "method", "status"], [])
        write(self.directory.name, "terms.csv", ["key", "role", "forms", "status", "note"], [
            ["severe", "context", "شدید|severe", "proposed", ""],
            ["drug_therapy", "intent", "دارودرمانی|drug therapy", "proposed", ""],
            ["pregnancy", "context", "بارداری|pregnancy", "proposed", ""],
            ["treatment", "intent", "درمان|treatment", "proposed", ""],
        ])
        (Path(self.directory.name) / "common_fa.txt").write_text("", encoding="utf-8")
        queries = [
            ("depression", "1", 5000), ("major depressive disorder", "2", 3000),
            ("major depressive disorder treatment", "3", 1600),
            ("severe depression", "4", 140), ("severe depression treatment", "5", 160),
            ("medications for depression", "6", 30), ("depression treatment", "7", 5000),
            ("depression pharmacotherapy", "8", 29), ("hypertension", "9", 4000),
            ("elevated blood pressure treatment", "10", 50), ("hypertension in pregnancy", "11", 3000),
            ("hypertension treatment", "12", 400), ("elevated blood pressure", "13", 700),
            ("elevated blood pressure pregnancy", "14", 70),
            ("psychotic depression treatment", "15", 60),
            ("treatment-resistant severe depression treatment", "16", 60),
            ("severe hypertension in pregnancy treatment", "17", 60),
            ("chronic hypertension in pregnancy treatment", "18", 60),
            ("gestational hypertension treatment", "19", 60),
        ]
        topics = {identifier: ["1725", "118269", "14685", ""] for _, identifier, _ in queries}
        self.lexicon = search_concepts.ConceptLexicon.from_catalog(
            queries, topics, set(), directory=self.directory.name)
        self.patch = patch.object(persian, "lexicon", return_value=self.lexicon)
        self.patch.start()

    def tearDown(self):
        self.patch.stop()
        self.directory.cleanup()

    def test_nested_condition_modifier_and_inner_intent_are_preserved(self):
        analysis = persian.analyze("دارودرمانی افسردگی اساسی شدید")
        labels = {row["en"] for row in analysis["subjects"]}
        self.assertIn("medications for depression", labels)
        self.assertIn("major depressive disorder", labels)
        self.assertIn("severe", analysis["contexts"])
        self.assertIn("drug_therapy", analysis["intents"])
        self.assertEqual(analysis["unknown_fa"], [])
        profile = persian.analysis_profile(analysis)
        self.assertEqual(profile["conditions"][0]["name"], "major depressive disorder")

    def test_tag_queries_keep_condition_modifier_and_treatment_variants(self):
        question = "دارودرمانی افسردگی اساسی شدید"
        analysis = persian.analyze(question)
        profile = persian.analysis_profile(analysis)
        tags = persian.tag_queries(analysis, question, profile)
        self.assertIn("medications for depression", tags)
        self.assertIn("major depressive disorder", tags)
        self.assertIn("major depressive disorder treatment", tags)
        self.assertIn("severe depression", tags)
        self.assertIn("severe depression treatment", tags)
        self.assertEqual(len(tags), len(set(tags)))

    def test_treatment_prefixed_phrase_keeps_inner_condition_and_qualifier_tags(self):
        analysis = persian.analyze("درمان فشار خون بالا در بارداری")
        labels = [row["en"] for row in analysis["subjects"]]
        self.assertIn("elevated blood pressure treatment", labels)
        self.assertIn("hypertension", labels)
        self.assertIn("pregnancy", analysis["contexts"])
        profile = persian.analysis_profile(analysis)
        tags = persian.tag_queries(analysis, "درمان فشار خون بالا در بارداری", profile)
        self.assertIn("hypertension in pregnancy", tags)
        self.assertIn("elevated blood pressure pregnancy", tags)

    def test_analysis_query_excludes_generic_intent_words(self):
        analysis = persian.analyze("دارودرمانی افسردگی اساسی شدید")
        self.assertIn("major depressive disorder", analysis["query"])
        self.assertNotIn("pharmacotherapy", analysis["query"])
        self.assertNotIn("drug therapy", analysis["query"])
        self.assertIn("pharmacotherapy", analysis["english_terms"])

    def test_clinical_queries_do_not_repeat_a_constraint_already_in_the_condition(self):
        profile = {"conditions": [{"name": "hypertension in pregnancy", "status": "reported"}],
                   "constraints": ["pregnancy"], "objectives": ["treatment"]}
        queries = persian.clinical_queries("hypertension treatment during pregnancy", {"subjects": []}, profile)
        self.assertTrue(queries)
        self.assertEqual(queries[0], "hypertension in pregnancy treatment")
        self.assertTrue(all("in pregnancy in pregnancy" not in query for query in queries))

    def test_unrequested_qualifiers_are_dropped_from_llm_tag_queries(self):
        q1 = "دارودرمانی افسردگی اساسی شدید"
        a1 = persian.analyze(q1)
        p1 = persian.analysis_profile(a1)
        self.assertEqual(
            persian.normalize_tag_queries([
                "major depressive disorder", "severe major depressive disorder",
                "psychotic depression treatment", "treatment-resistant severe depression treatment",
            ], question=q1, analysis=a1, profile=p1),
            ["major depressive disorder", "severe major depressive disorder"])
        q2 = "درمان فشار خون بالا در بارداری"
        a2 = persian.analyze(q2)
        p2 = persian.analysis_profile(a2)
        self.assertEqual(
            persian.normalize_tag_queries([
                "hypertension in pregnancy", "severe hypertension in pregnancy treatment",
                "gestational hypertension treatment", "chronic hypertension in pregnancy treatment",
            ], question=q2, analysis=a2, profile=p2),
            ["hypertension in pregnancy", "gestational hypertension treatment"])

    def test_llm_tags_are_validated_against_catalog_aliases(self):
        self.assertEqual(
            persian.normalize_tag_queries([
                "Major depressive disorder treatment", "severe depression",
                "not a real catalog phrase", "افسردگی اساسی",
            ]),
            ["major depressive disorder treatment", "severe depression", "major depressive disorder"],
        )
