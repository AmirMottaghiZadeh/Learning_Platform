"""Structured streaming: completed paragraphs arrive with resolved citations."""
from django.test import SimpleTestCase

from apps.ai_lab.answer_stream import AnswerBlockStream
from apps.ai_lab.passages import Passage


def _passage(identifier, text):
    return Passage(
        identifier, "10", "Reference title", "Treatment", text,
        {"screen": "uptodateArticle", "params": {
            "id": "10", "sectionId": "H1", "searchAnchor": "utd-" + "a" * 32,
            "searchContentHash": "b" * 64}},
        "b" * 64, heading_path=("Treatment",),
    )


class AnswerBlockStreamTests(SimpleTestCase):
    def test_completed_paragraph_is_emitted_with_its_citation(self):
        events = []
        stream = AnswerBlockStream([_passage("P1", "Start 10 mg daily.")], events.append)
        stream.feed("**دوز:** ")
        stream.feed("شروع ۱۰ میلی‌گرم روزانه است. [P1]\n\n")
        blocks = [event for event in events if event["type"] == "answer_block"]
        self.assertEqual(len(blocks), 1)
        block = blocks[0]["block"]
        self.assertEqual(block["source_ids"], ["P1"])
        self.assertNotIn("[P1]", block["text_fa"])
        self.assertEqual([citation["source_id"] for citation in blocks[0]["citations"]], ["P1"])
        self.assertEqual(blocks[0]["block_index"], 0)

    def test_partial_text_streams_as_delta_until_a_block_boundary(self):
        events = []
        stream = AnswerBlockStream([_passage("P1", "Start 10 mg daily.")], events.append)
        stream.feed("جملهٔ اول [P1]")
        self.assertFalse([event for event in events if event["type"] == "answer_block"])
        self.assertTrue([event for event in events if event["type"] == "answer_delta"])
        stream.feed("\n\nجملهٔ دوم [P1]")
        blocks = [event for event in events if event["type"] == "answer_block"]
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["block"]["text_fa"], "جملهٔ اول [P1]".replace(" [P1]", ""))

    def test_flush_emits_the_unfinished_tail_and_reset_clears_state(self):
        events = []
        stream = AnswerBlockStream([_passage("P1", "Start 10 mg daily.")], events.append)
        stream.feed("جملهٔ پایانی [P1]")
        stream.flush()
        blocks = [event for event in events if event["type"] == "answer_block"]
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["block"]["source_ids"], ["P1"])

        stream.reset([_passage("P2", "Another source.")])
        stream.feed("متن دوم [P2]\n\n")
        blocks = [event for event in events if event["type"] == "answer_block"]
        self.assertEqual(blocks[-1]["block"]["source_ids"], ["P2"])
        self.assertEqual(blocks[-1]["block_index"], 0)
