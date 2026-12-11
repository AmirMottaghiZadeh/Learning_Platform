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
