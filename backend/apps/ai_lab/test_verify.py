from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from apps.ai_lab import telemetry, verify
from apps.ai_lab.provider import ProviderError


@override_settings(RUNNING_TESTS=False, AI_LAB_VERIFY_ENABLED=True, AI_LAB_VERIFY_MODE="embedding")
class VerificationTelemetryTests(SimpleTestCase):
    def test_the_verifier_records_its_own_stage(self):
        trace = telemetry.Trace()
        passages = {"P1": SimpleNamespace(text="Original English source paragraph about the drug.")}
        with patch.object(verify.embeddings, "embed", return_value=([[1.0, 0.0], [1.0, 0.0]], {})), trace.activate():
            claims, audit = verify.verify_claims([{"text": "ادعای فارسی", "source_ids": ["P1"]}], passages)
        self.assertEqual(audit["checked"], 1)
        self.assertEqual(claims[0]["verification"], "supported")
        self.assertIn("verification", trace.snapshot()["operations"])


@override_settings(RUNNING_TESTS=False, AI_LAB_VERIFY_ENABLED=True, AI_LAB_VERIFY_MODE="llm",
                   AI_LAB_VERIFY_MAX_OUTPUT_TOKENS=2400)
class LlmVerificationTests(SimpleTestCase):
    """chat() returns (data, meta); reading the tuple as a payload silently
    turned every LLM verdict into an AttributeError, so the verifier never
    checked a claim while still paying for the call."""

    def test_llm_verdicts_are_applied_to_the_claims(self):
        passages = {"P1": SimpleNamespace(text="Original English source paragraph.")}
        claims = [{"text": "ادعای اول", "source_ids": ["P1"]},
                  {"text": "ادعای دوم", "source_ids": ["P1"]}]
        verdicts = {"verdicts": [{"id": 1, "verdict": "supported", "reason": ""},
                                 {"id": 2, "verdict": "unsupported", "reason": "different population"}]}
        with patch.object(verify, "chat", return_value=(verdicts, {})):
            checked, audit = verify.verify_claims(claims, passages)
        self.assertEqual(checked[0]["verification"], "supported")
        self.assertEqual(checked[1]["verification"], "unsupported")
        self.assertEqual(audit["checked"], 2)
        self.assertEqual(audit["unsupported"], 1)

    def test_the_configured_output_budget_is_used(self):
        captured = {}

        def fake_chat(alias, prompt, payload, max_tokens, **kwargs):
            captured["max_tokens"] = max_tokens
            return {"verdicts": [{"id": 1, "verdict": "supported", "reason": ""}]}, {}

        with patch.object(verify, "chat", side_effect=fake_chat):
            verify.verify_claims([{"text": "ادعا", "source_ids": ["P1"]}],
                                 {"P1": SimpleNamespace(text="Original English source.")})
        self.assertEqual(captured["max_tokens"], 2400)

    def test_a_provider_failure_keeps_claims_unchecked(self):
        with patch.object(verify, "chat", side_effect=ProviderError("PROVIDER_UNAVAILABLE")):
            checked, audit = verify.verify_claims(
                [{"text": "ادعا", "source_ids": ["P1"]}],
                {"P1": SimpleNamespace(text="Original English source.")})
        self.assertEqual(checked[0]["verification"], "unchecked")
        self.assertEqual(audit["error"], "PROVIDER_UNAVAILABLE")
        self.assertEqual(audit["checked"], 0)
