from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, override_settings

import config.celery as celery_module


@override_settings(AI_LAB_ENABLED=True)
class WorkerWarmupTests(SimpleTestCase):
    def test_a_high_concurrency_worker_skips_the_lexicon_warmup(self):
        # Twelve children each holding a ~111MB lexicon is what killed the
        # container; the parent builds it only for a small pool.
        with patch("apps.ai_lab.warmup.warm_worker") as warm:
            celery_module._warm_search_worker(sender=SimpleNamespace(concurrency=12))
            self.assertEqual(warm.call_count, 0)
            celery_module._warm_search_worker(sender=SimpleNamespace(concurrency=2))
            self.assertEqual(warm.call_count, 1)

    def test_the_warmup_can_be_disabled_without_a_deploy(self):
        with patch("apps.ai_lab.warmup.warm_worker") as warm, \
                patch.dict("os.environ", {"AI_LAB_WORKER_WARMUP": "0"}):
            celery_module._warm_search_worker(sender=SimpleNamespace(concurrency=2))
        warm.assert_not_called()

    def test_a_non_search_worker_never_loads_the_search_caches(self):
        with patch("apps.ai_lab.warmup.warm_worker") as warm, \
                patch.dict("os.environ", {"SERVICE_ROLE": "otp-worker"}):
            celery_module._warm_search_worker(sender=SimpleNamespace(concurrency=2))
        warm.assert_not_called()

    def test_a_child_warms_in_the_background_when_the_parent_skipped(self):
        with patch.object(celery_module, "_PARENT_WARMED", False), \
                patch("apps.ai_lab.warmup.warm_worker_in_background") as warm, \
                patch.dict("os.environ", {"SERVICE_ROLE": "ai-search-worker",
                                          "AI_LAB_WORKER_CONCURRENCY": "2"}):
            celery_module._warm_search_worker_child(sender=SimpleNamespace(concurrency=2))
        self.assertEqual(warm.call_count, 1)

    def test_a_child_never_repeats_a_parent_warmup(self):
        with patch.object(celery_module, "_PARENT_WARMED", True), \
                patch("apps.ai_lab.warmup.warm_worker_in_background") as warm, \
                patch.dict("os.environ", {"SERVICE_ROLE": "ai-search-worker"}):
            celery_module._warm_search_worker_child(sender=SimpleNamespace(concurrency=2))
        warm.assert_not_called()

    def test_a_high_concurrency_child_skips_background_warmup(self):
        with patch.object(celery_module, "_PARENT_WARMED", False), \
                patch("apps.ai_lab.warmup.warm_worker_in_background") as warm, \
                patch.dict("os.environ", {"SERVICE_ROLE": "ai-search-worker"}):
            celery_module._warm_search_worker_child(sender=SimpleNamespace(concurrency=12))
        warm.assert_not_called()
