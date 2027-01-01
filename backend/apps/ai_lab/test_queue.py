"""Admission under capacity pressure: refuse at once, never park a user.

A smart search is something the user waits for on screen. Holding the request
in a queue for minutes and then failing it at its own deadline is worse than
an immediate answer the client can retry in seconds, so there is no waiting
queue at all: a search either gets a slot and starts, or gets 429 AI_LAB_BUSY.
"""
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.cache import caches
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from . import runner, views
from .models import SearchRun

TEST_CACHES = {name: {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": f"queue-{name}"}
               for name in ["default", "throttle", "ai_lab"]}


@override_settings(CACHES=TEST_CACHES, AI_LAB_ENABLED=True, AI_LAB_SEARCH_ENGINE="hybrid",
                   AI_LAB_EVENT_REDIS_URL="", AI_LAB_EXECUTOR="thread", ENVIRONMENT="local",
                   AI_LAB_FEEDBACK_ENABLED=False, AI_LAB_STREAM_ANSWER_DRAFTS=False,
                   AI_LAB_MAX_CONCURRENT_JOBS=2, AI_LAB_MAX_CONCURRENT_SLOTS=64)
class AdmissionCapacityTests(TestCase):
    def setUp(self):
        caches["throttle"].clear()
        self.senders = []
        for number in range(6):
            user = get_user_model().objects.create_user(f"queue-user-{number}", is_staff=True, is_superuser=True)
            client = APIClient()
            client.force_authenticate(user)
            self.senders.append(client)
        self.enqueue = patch.object(views._executor, "submit").start()
        self.addCleanup(patch.stopall)

    def submit(self, number, **changes):
        payload = {"question": f"پرسش ظرفیت شمارهٔ {number}", "model": "luna",
                   "sources": ["uptodate"], "request_id": f"queue-request-{number}"}
        return self.senders[number].post("/api/v1/ai-lab/ask/", {**payload, **changes}, format="json")

    def test_full_capacity_refuses_immediately_instead_of_waiting(self):
        self.assertEqual(self.submit(0).status_code, 202)
        self.assertEqual(self.submit(1).status_code, 202)
        third = self.submit(2)
        self.assertEqual(third.status_code, 429)
        self.assertEqual(third.data["code"], "AI_LAB_BUSY")
        # Nothing is parked: no row is left waiting for a slot.
        self.assertEqual(SearchRun.objects.filter(status="queued", slot="").count(), 0)
        self.assertEqual(self.enqueue.call_count, 2)

    def test_a_freed_slot_lets_the_next_search_start_immediately(self):
        self.submit(0)
        self.submit(1)
        self.assertEqual(self.submit(2).status_code, 429)
        # Both searches finish: the persisted rows stop holding their slots and
        # the cache leases go with them.
        SearchRun.objects.filter(slot__gt="").update(status="complete")
        cache = caches["throttle"]
        for slot in runner._slot_names():
            cache.delete(slot)
        for user in get_user_model().objects.filter(username__startswith="queue-user-"):
            cache.delete(f"ai-lab:user:{user.pk}")
        # A fresh request id: the refused one left a failed run behind, and
        # replaying that id would return it instead of starting new work.
        retry = self.submit(2, request_id="queue-request-2-retry")
        self.assertEqual(retry.status_code, 202)
        self.assertEqual(self.enqueue.call_count, 3)

    @override_settings(AI_LAB_MAX_CONCURRENT_JOBS=32, AI_LAB_MAX_CONCURRENT_SLOTS=8)
    def test_deployment_ceiling_caps_the_slot_names(self):
        self.assertEqual(runner._capacity(), 8)
        self.assertEqual(len(runner._slot_names()), 8)

    def test_a_refused_request_leaves_no_run_behind(self):
        self.submit(0)
        self.submit(1)
        self.assertEqual(self.submit(2).status_code, 429)
        # The refused attempt created a row only to mark it failed; the retry
        # is admitted as a fresh search, not as a duplicate of a waiting one.
        self.assertEqual(SearchRun.objects.filter(status="queued", slot="").count(), 0)
