from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from apps.accounts import sms
from apps.ai_lab import loadtest, provider, streaming, verify
from apps.ai_lab import hybrid_agent, question_profile
from apps.ai_retrieval import embeddings, rerank


class FakeUser:
    def __init__(self, username):
        self.username = username

    def get_username(self):
        return self.username


def request_for(username):
    return SimpleNamespace(user=FakeUser(username))


@override_settings(LOADTEST_FAKE_PROVIDER=True, LOADTEST_USER_PREFIX="loadtest_")
class ActivationTests(SimpleTestCase):
    def test_only_the_reserved_prefix_activates_the_fake(self):
        self.assertTrue(loadtest.is_test_user(FakeUser("loadtest_7")))
        self.assertFalse(loadtest.is_test_user(FakeUser("ali")))
        self.assertFalse(loadtest.is_test_user(None))

    def test_the_context_is_scoped_to_the_request(self):
        with loadtest.fake_for(request_for("loadtest_7")):
            self.assertTrue(loadtest.active())
        self.assertFalse(loadtest.active())

    def test_a_real_account_keeps_the_real_provider(self):
        with loadtest.fake_for(request_for("ali")):
            self.assertFalse(loadtest.active())

    @override_settings(LOADTEST_FAKE_PROVIDER=False)
    def test_the_flag_off_keeps_everyone_real(self):
        with loadtest.fake_for(request_for("loadtest_7")):
            self.assertFalse(loadtest.active())


class ReplyShapeTests(SimpleTestCase):
    def test_rerank_returns_every_offered_label(self):
        data, _meta = loadtest.chat_reply(rerank.PROMPT, {"candidates": [{"id": "c1"}, {"id": "c2"}]})
        self.assertEqual(data, {"order": ["c1", "c2"]})

    def test_verification_returns_one_verdict_per_claim(self):
        data, _meta = loadtest.chat_reply(
            verify.VERIFY_PROMPT, {"claims": [{"id": 1, "claim": "a"}, {"id": 2, "claim": "b"}]})
        self.assertEqual([row["verdict"] for row in data["verdicts"]], ["supported", "supported"])

    def test_the_plan_tool_call_passes_the_production_validators(self):
        from apps.ai_lab import structured_agent
        messages = [{"role": "system", "content": structured_agent.PLAN_PROMPT},
                    {"role": "user", "content": '{"question": "دوز آسپرین در بارداری چیست؟"}'}]
        message, _meta = loadtest.stream_reply(messages)
        arguments = hybrid_agent._arguments(message["tool_calls"][0])
        self.assertEqual(arguments["query"], "دوز آسپرین در بارداری چیست؟")
        self.assertEqual(question_profile.validate(arguments["question_profile"])["kind"], "general")

    def test_the_writer_cites_a_real_evidence_id(self):
        from apps.ai_lab import structured_agent
        deltas = []
        messages = [{"role": "system", "content": structured_agent.ANSWER_PROMPT},
                    {"role": "user", "content": '{"evidence": {"sources": [{"id": "P4"}]}}'}]
        message, _meta = loadtest.stream_reply(messages, on_delta=deltas.append)
        self.assertIn("[P4]", message["content"])
        self.assertEqual("".join(deltas), message["content"])

    def test_an_unknown_prompt_fails_loudly(self):
        with self.assertRaises(provider.ProviderError) as caught:
            loadtest.chat_reply("a prompt this fake does not know", {})
        self.assertEqual(caught.exception.code, "LOADTEST_UNSUPPORTED_PROMPT")


@override_settings(LOADTEST_FAKE_PROVIDER=True, LOADTEST_USER_PREFIX="loadtest_",
                   AI_LAB_EMBEDDING_DIMENSIONS=16)
class ProviderInterceptionTests(SimpleTestCase):
    def test_chat_and_stream_use_the_fake_inside_the_context(self):
        with loadtest.fake_for(request_for("loadtest_1")):
            data, _meta = provider.chat("luna", rerank.PROMPT, {"candidates": [{"id": "c1"}]})
            self.assertEqual(data["order"], ["c1"])
            with self.assertRaises(provider.ProviderError):
                streaming.stream_chat([{"role": "system", "content": "unknown prompt"},
                                       {"role": "user", "content": "{}"}])

    def test_embeddings_are_deterministic_unit_vectors(self):
        with loadtest.fake_for(request_for("loadtest_1")):
            first, _ = embeddings.embed(["same text"])
            second, _ = embeddings.embed(["same text"])
        self.assertEqual(first, second)
        self.assertEqual(len(first[0]), 16)
        self.assertAlmostEqual(sum(value * value for value in first[0]), 1.0, places=9)

    def test_outside_the_context_nothing_is_faked(self):
        self.assertFalse(loadtest.active())


@override_settings(LOADTEST_FAKE_PROVIDER=True, LOADTEST_PHONE_PREFIX="090000000",
                   SMS_BACKEND="smsir", SMSIR_API_KEY="k", SMSIR_OTP_TEMPLATE_ID=1)
class SmsSuppressionTests(SimpleTestCase):
    def test_a_reserved_number_never_reaches_the_provider(self):
        sms.outbox.clear()
        with patch.object(sms, "_send_smsir", side_effect=AssertionError("provider called")):
            self.assertEqual(sms.send_code("09000000012", "12345"), "")
        self.assertEqual([(row.phone, row.code) for row in sms.outbox], [("09000000012", "12345")])

    def test_an_ordinary_number_still_uses_the_provider(self):
        with patch.object(sms, "_send_smsir", return_value="msg-id") as send:
            self.assertEqual(sms.send_code("09121234567", "12345"), "msg-id")
        send.assert_called_once_with("09121234567", "12345")

    @override_settings(LOADTEST_FAKE_PROVIDER=False)
    def test_with_the_flag_off_the_reserved_number_is_real(self):
        with patch.object(sms, "_send_smsir", return_value="msg-id") as send:
            self.assertEqual(sms.send_code("09000000012", "12345"), "msg-id")
        send.assert_called_once()
