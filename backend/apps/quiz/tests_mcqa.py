from django.test import TestCase

from .models import McqaQuestion, QuizQuestion, QuizSession


class McqaModelTests(TestCase):
    def test_question_keeps_options_and_zero_based_key(self):
        q = McqaQuestion.objects.create(
            uid="medmcqa:train:1", question_fa="کدام؟",
            options_fa=["الف", "ب", "ج", "د"], options_en=["a", "b", "c", "d"],
            correct_index=1, atc_l2="C01", match_kind="answer",
        )
        self.assertEqual(q.options_fa[1], "ب")
        self.assertEqual(q.options_en[1], "b")
        self.assertEqual(q.atc_l2, "C01")

    def test_session_source_defaults_to_bank(self):
        self.assertEqual(QuizSession._meta.get_field("source").default, "bank")

    def test_quiz_question_can_point_at_an_mcqa_row(self):
        field = QuizQuestion._meta.get_field("mcqa_question")
        self.assertTrue(field.null)
        self.assertEqual(field.remote_field.model, McqaQuestion)


class McqaMatchingTests(TestCase):
    def setUp(self):
        from .mcqa_matching import DrugMatcher

        self.matcher = DrugMatcher([
            ("phenytoin", {"N03"}), ("ethosuximide", {"N03"}),
            ("metoprolol", {"C07"}), ("propranolol", {"C07"}),
            ("indomethacin", {"M01", "M02", "M04", "C01", "A01", "B01"}),
            ("timolol", {"C07", "S01"}),
            ("lithium carbonate", {"N05"}),
        ])
        self.freq = {"N03": 2, "C07": 2, "M01": 1, "S01": 1, "N05": 1}

    def test_matches_word_boundaries_and_salt_alias(self):
        self.assertEqual(self.matcher.match("Lithium is used here"), {"lithium carbonate"})
        self.assertEqual(self.matcher.match("phenytoins"), {"phenytoin"})
        self.assertEqual(self.matcher.match("metoprololol"), set())

    def test_stem_drug_wins_over_options(self):
        from .mcqa_matching import classify_question

        r = classify_question(
            question="Metoprolol is preferred over propranolol because",
            options=["a", "b", "c", "d"], correct_index=0,
            matcher=self.matcher, l2_frequency=self.freq,
        )
        self.assertEqual((r.atc_l2, r.match_kind), ("C07", "stem"))

    def test_correct_option_is_used_when_the_stem_has_no_drug(self):
        from .mcqa_matching import classify_question

        r = classify_question(
            question="The drug used in petit mal is",
            options=["Phenytoin", "Ethosuximide", "x", "y"], correct_index=1,
            matcher=self.matcher, l2_frequency=self.freq,
        )
        self.assertEqual((r.atc_l2, r.match_kind), ("N03", "answer"))
        self.assertEqual(r.drug_names, ("ethosuximide",))

    def test_majority_atc_section_picks_the_drug_class(self):
        from .mcqa_matching import classify_question

        r = classify_question(
            question="Which is uricosuric", options=["a", "b", "c", "Indomethacin"],
            correct_index=3, matcher=self.matcher, l2_frequency=self.freq,
        )
        self.assertEqual(r.atc_l2, "M01")

    def test_ophthalmic_code_is_dropped_without_eye_context(self):
        from .mcqa_matching import classify_question

        r = classify_question(
            question="Timolol causes bronchospasm", options=["a", "b", "c", "d"],
            correct_index=0, matcher=self.matcher, l2_frequency=self.freq,
        )
        self.assertEqual(r.atc_l2, "C07")

    def test_no_known_drug_gives_the_general_bucket(self):
        from .mcqa_matching import classify_question

        r = classify_question(
            question="Schizophrenia is treated by", options=["a", "b", "c", "d"],
            correct_index=0, matcher=self.matcher, l2_frequency=self.freq,
        )
        self.assertEqual((r.atc_l2, r.match_kind, r.drug_names), ("", "none", ()))
