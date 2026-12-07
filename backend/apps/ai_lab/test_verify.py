from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

from apps.ai_lab import telemetry, verify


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
