"""Phase 7 regression tests for calibrated stage gates (streaming tests remain elsewhere)."""
from django.test import SimpleTestCase

from apps.ai_lab import phase_c


class Phase7GateTests(SimpleTestCase):
    def test_calibrated_gates_have_stage_budgets(self):
        gates = phase_c.load_gates()
        self.assertEqual(gates["version"], "phase-c-gates-2026-12-24-v2")
        self.assertIn("retrieval", gates["latency_ms"]["stage_p95_ms"])
        self.assertLessEqual(gates["metrics"]["completeness"]["min"], 0.5684)
        self.assertLessEqual(gates["metrics"]["dose_coverage"]["min"], 0.6654)
