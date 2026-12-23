import json
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.cache import caches
from django.test import TestCase, SimpleTestCase, override_settings
from rest_framework.test import APIClient

from . import events, jobs, runner, job_store, views
from .models import SearchRun
from .provider import ProviderError

TEST_CACHES = {name: {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": f"durable-{name}"}
               for name in ["default", "throttle", "ai_lab"]}


@override_settings(CACHES=TEST_CACHES, AI_LAB_ENABLED=True, AI_LAB_SEARCH_ENGINE="hybrid",
                   AI_LAB_EVENT_REDIS_URL="", AI_LAB_EXECUTOR="thread", ENVIRONMENT="local",
                   AI_LAB_FEEDBACK_ENABLED=False, AI_LAB_STREAM_ANSWER_DRAFTS=False)
class DurableSearchTests(TestCase):
    def setUp(self):
        caches["throttle"].clear()
        self.user = get_user_model().objects.create_user("stream-owner", is_staff=True, is_superuser=True)
        self.other = get_user_model().objects.create_user("stream-other", is_staff=True, is_superuser=True)
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.payload = {"question": "پرسش خصوصی از منابع", "model": "luna", "sources": ["uptodate"], "request_id": "client-one"}
        self.enqueue = patch.object(views._executor, "submit").start()
        self.addCleanup(patch.stopall)

    def submit(self, **changes):
        return self.client.post("/api/v1/ai-lab/ask/", {**self.payload, **changes}, format="json")

    def test_idempotent_post_enqueues_once_and_rejects_changed_payload(self):
        first = self.submit()
        self.assertEqual(first.status_code, 202)
        self.assertEqual(self.submit().data, first.data)
        self.assertEqual(self.enqueue.call_count, 1)
        self.assertEqual(self.submit(question="پرسش دیگری از منابع").status_code, 409)
        self.assertEqual(SearchRun.objects.count(), 1)
        run = SearchRun.objects.get()
        self.assertNotIn(self.payload["question"], run.encrypted_payload)
        self.assertEqual(job_store.decode(run.encrypted_payload)["question"], self.payload["question"])

    def test_history_is_paginated_and_keeps_outline_results_private_after_cache_loss(self):
        questions = [f"پرسش مستند شمارهٔ {number}" for number in range(22)]
        for owner, entries in ((self.user, questions), (self.other, ["پرسش خصوصی حساب دیگر"])):
            for question in entries:
                SearchRun.objects.create(owner=owner, client_id=str(uuid4()), status="complete", payload_digest="test",
                    encrypted_payload=job_store.encode({**self.payload, "question": question, "_pipeline": "outline-v1"}),
                    encrypted_result=job_store.encode({"status": "complete", "result": {"parts": []}}))
        caches["throttle"].clear()
        page = self.client.get("/api/v1/ai-lab/history/")
        self.assertEqual(page.status_code, 200)
        self.assertEqual(page["Cache-Control"], "private, no-store")
        self.assertEqual([entry["question"] for entry in page.data["results"]], questions[:1:-1])
        cursor = page.data["next_cursor"]
        older = self.client.get("/api/v1/ai-lab/history/", {"cursor": cursor})
        self.assertEqual([entry["question"] for entry in older.data["results"]], questions[1::-1])
        identifier = older.data["results"][0]["job_id"]
        record = self.client.get(f"/api/v1/ai-lab/results/{identifier}/")
        self.assertEqual(record.data["result"], {"parts": []})
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(f"/api/v1/ai-lab/results/{identifier}/").status_code, 404)

    @override_settings(AI_LAB_PUBLIC_ENABLED=True, AI_LAB_USER_IDS=set(), AI_LAB_ROLLOUT_PERCENT=0)
    def test_public_learners_can_submit_but_cannot_read_each_others_jobs(self):
        learner = get_user_model().objects.create_user("public-stream-owner")
        other = get_user_model().objects.create_user("public-stream-other")
        self.client.force_authenticate(learner)
        response = self.submit()
        self.assertEqual(response.status_code, 202)
        identifier = response.data["job_id"]
        self.assertEqual(SearchRun.objects.get(pk=identifier).owner_id, learner.pk)
        self.enqueue.assert_called_once()
        self.client.force_authenticate(other)
        self.assertEqual(self.client.get(f"/api/v1/ai-lab/results/{identifier}/").status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/ai-lab/results/{identifier}/stream/").status_code, 404)
        self.assertEqual(self.client.post(f"/api/v1/ai-lab/results/{identifier}/cancel/").status_code, 404)

    @override_settings(AI_LAB_PUBLIC_ENABLED=True)
    def test_plan_is_rechecked_when_queued_search_starts_before_any_model_call(self):
        from apps.billing import config
        from apps.billing.models import BillingSettings, PlanFeature
        from apps.ai_wallet.models import CreditReservation
        BillingSettings.objects.update_or_create(pk=1, defaults={"enforcement_enabled": True})
        self.addCleanup(config.clear_cache)
        learner = get_user_model().objects.create_user("queued-plan-learner")
        self.client.force_authenticate(learner)
        response = self.submit()
        self.assertEqual(response.status_code, 202)
        identifier = response.data["job_id"]
        PlanFeature.objects.filter(plan__is_free=True, feature__key="smart_search").delete()
        with patch.object(views, "answer") as answer, patch.object(views, "close_old_connections"), \
                patch.object(runner, "close_old_connections"):
            runner.execute(identifier)
        answer.assert_not_called()
        result = jobs.read(identifier, learner.pk)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error"]["code"], "PREMIUM_REQUIRED")
        self.assertEqual(result["error"]["details"]["feature"], "smart_search")
        reservation = CreditReservation.objects.get(pk=identifier)
        self.assertEqual(reservation.charged, 0)
        self.assertEqual(reservation.status, "settled")

    def test_broker_messages_only_contain_job_ids(self):
        with override_settings(AI_LAB_EXECUTOR="celery", CELERY_TASK_ALWAYS_EAGER=False), patch("apps.ai_lab.tasks.run_search.apply_async") as queued:
            response = self.submit()
        self.assertEqual(response.status_code, 202)
        queued.assert_called_once_with(args=[response.data["job_id"]], queue="ai_search")
        self.enqueue.assert_not_called()

    def test_local_eager_setting_for_other_features_never_runs_ai_in_the_web_request(self):
        with override_settings(AI_LAB_EXECUTOR="celery",CELERY_TASK_ALWAYS_EAGER=True,CELERY_BROKER_URL="redis://localhost/4"),patch("config.celery.app.send_task") as queued:
            response=self.submit()
        self.assertEqual(response.status_code,202)
        queued.assert_called_once_with("ai_lab.run_search",args=[response.data["job_id"]],queue="ai_search")
        self.enqueue.assert_not_called()

    def test_event_failure_prevents_paid_work_and_does_not_leave_a_live_job(self):
        with patch.object(events, "last_sequence", side_effect=ProviderError("SEARCH_EVENT_STORE_UNAVAILABLE")):
            self.assertEqual(self.submit().status_code, 503)
        self.assertEqual(SearchRun.objects.count(), 0)
        self.enqueue.assert_not_called()

    def test_queue_redelivery_does_not_start_the_provider_again(self):
        identifier = self.submit().data["job_id"]
        with patch.object(runner, "close_old_connections"), patch.object(views, "_run") as run:
            runner.execute(identifier)
            runner.execute(identifier)
        run.assert_called_once()
        self.assertTrue(run.call_args.kwargs["durable"])
        self.assertEqual(SearchRun.objects.get().status, "running")

    def test_missing_cache_recovers_same_owned_job_from_durable_state(self):
        identifier = self.submit().data["job_id"]
        caches["throttle"].clear()
        self.assertEqual(self.client.get("/api/v1/ai-lab/active/").data["active_job"]["job_id"], identifier)
        self.client.force_authenticate(self.other)
        self.assertEqual(self.client.get(f"/api/v1/ai-lab/results/{identifier}/").status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/ai-lab/results/{identifier}/stream/").status_code, 404)
        self.assertEqual(self.client.post(f"/api/v1/ai-lab/results/{identifier}/cancel/").status_code, 404)

    def test_queued_cancellation_releases_capacity_and_never_calls_a_model(self):
        identifier = self.submit().data["job_id"]
        self.assertEqual(self.client.post(f"/api/v1/ai-lab/results/{identifier}/cancel/").status_code, 200)
        with patch.object(runner, "close_old_connections"), patch.object(views, "_run") as run:
            runner.execute(identifier)
        run.assert_not_called()
        self.assertIsNone(jobs.active(self.user.pk))
        result = self.client.get(f"/api/v1/ai-lab/results/{identifier}/").data
        self.assertEqual(result["error"]["code"], "SEARCH_CANCELLED")

    def test_replayed_stream_has_ordered_sources_then_complete_and_no_private_payload(self):
        identifier = self.submit().data["job_id"]
        events.append(identifier, {"type": "sources", "findings": [{"id": "0:10:P1"}]})
        events.append(identifier, {"type": "complete", "job": {"status": "complete", "result": {"parts": []}}})
        response = self.client.get(f"/api/v1/ai-lab/results/{identifier}/stream/?after_sequence=0", HTTP_ACCEPT="application/x-ndjson")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["X-Accel-Buffering"], "no")
        content = b"".join(response.streaming_content).decode()
        rows = [json.loads(line) for line in content.splitlines()]
        self.assertEqual([row["sequence"] for row in rows], [1, 2, 3])
        self.assertEqual([row["type"] for row in rows], ["snapshot", "sources", "complete"])
        self.assertNotIn("encrypted_payload", content)
        self.assertNotIn(self.payload["question"], content)
        self.assertEqual(self.enqueue.call_count, 1)

    def test_result_survives_cache_loss_and_retrieved_sources_are_upgraded(self):
        identifier = self.submit().data["job_id"]
        citation = {"source_id": "P1", "verification": "retrieved", "summary_fa": ""}
        def produce(*args, **kwargs):
            publish = args[6]
            event = {"part_index": 0, "question_fa": "سؤال", "article_id": "10", "citations": [citation]}
            publish(event)
            publish({**event, "citations": [{**citation, "verification": "verified", "summary_fa": "متن تأییدشده"}]})
            kwargs["on_event"]({"type": "answer_delta", "part_index": 0, "text": "پیش‌نویس"})
            return {"parts": [], "model": "luna"}
        with patch.object(views, "answer", side_effect=produce), patch.object(views, "close_old_connections"), patch.object(runner, "close_old_connections"):
            runner.execute(identifier)
        run = SearchRun.objects.get()
        self.assertEqual(run.status, "complete")
        result = jobs.read(identifier, self.user.pk)
        self.assertEqual(len(result["findings"]), 1)
        self.assertEqual(result["findings"][0]["citation"]["verification"], "verified")
        self.assertNotIn("answer_drafts", result)
        caches["throttle"].clear()
        restored = jobs.read(identifier, self.user.pk)
        self.assertEqual(restored["status"], "complete")
        self.assertEqual(restored["findings"], result["findings"])

    def test_sql_final_state_wins_over_stale_running_cache_after_redis_recovery(self):
        identifier = self.submit().data["job_id"]
        SearchRun.objects.filter(pk=identifier).update(status="complete",
            encrypted_result=job_store.encode({"status":"complete","result":{"parts":[]}}))
        response = self.client.get(f"/api/v1/ai-lab/results/{identifier}/")
        self.assertEqual(response.data["status"], "complete")
        self.assertNotIn("error", response.data)

    @override_settings(AI_LAB_QUEUE_MAX_WAIT_SECONDS=600)
    def test_a_running_job_expires_when_its_worker_stops_heartbeating(self):
        identifier = self.submit().data["job_id"]
        created = caches["throttle"].get(f"ai-lab:job:{identifier}")["created_at"]
        with patch.object(jobs.time, "time", return_value=created+10):
            self.assertEqual(jobs.read(identifier, self.user.pk)["status"], "running")
        with patch.object(jobs.time, "time", return_value=created+60):
            self.assertEqual(jobs.read(identifier, self.user.pk)["error"]["code"], "EXPERIMENT_EXPIRED")
        self.assertEqual(SearchRun.objects.get(pk=identifier).status, "failed")

    def test_healthy_worker_cache_read_skips_sql_while_client_still_checks_final_state(self):
        identifier = self.submit().data["job_id"]
        with self.assertNumQueries(0):
            self.assertEqual(jobs.read(identifier, self.user.pk, verify_sql=False)["status"], "running")
        SearchRun.objects.filter(pk=identifier).update(status="complete",
            encrypted_result=job_store.encode({"status":"complete","result":{"parts":[]}}))
        self.assertEqual(jobs.read(identifier, self.user.pk)["status"], "complete")

    @override_settings(AI_LAB_FEEDBACK_ENABLED=True)
    def test_feedback_database_is_not_on_the_answer_delivery_path(self):
        identifier = self.submit().data["job_id"]
        with patch.object(views, "answer", return_value={"parts":[]}), patch.object(views,"close_old_connections"), \
                patch.object(runner,"close_old_connections"), patch("apps.ai_feedback.services.save_answer") as store:
            runner.execute(identifier)
        store.assert_not_called()
        self.assertTrue(jobs.read(identifier,self.user.pk)["feedback_available"])

    @override_settings(AI_LAB_MAX_CONCURRENT_JOBS=2)
    def test_redis_loss_does_not_allow_more_jobs_than_the_persisted_capacity(self):
        self.assertEqual(self.submit().status_code,202)
        caches["throttle"].clear()
        self.client.force_authenticate(self.other)
        self.assertEqual(self.submit(request_id="other-request").status_code,202)
        third=get_user_model().objects.create_user("stream-third",is_staff=True,is_superuser=True)
        self.client.force_authenticate(third)
        response=self.submit(request_id="third-request")
        # Past the persisted capacity the search is refused at once; it is
        # never parked in a queue and never reaches a worker.
        self.assertEqual(response.status_code,429)
        self.assertEqual(response.data["code"],"AI_LAB_BUSY")
        self.assertEqual(SearchRun.objects.filter(status__in=["queued","running"],slot__gt="").count(),2)
        self.assertEqual(SearchRun.objects.filter(status="queued",slot="").count(),0)
        self.assertEqual(self.enqueue.call_count,2)

    @override_settings(AI_LAB_LOCAL_LEXICAL_PILOT=True)
    def test_local_lexical_pilot_stays_admin_only_even_with_an_allowlisted_learner(self):
        learner=get_user_model().objects.create_user("pilot-learner")
        self.assertTrue(self.client.get("/api/v1/ai-lab/status/").data["enabled"])
        self.client.force_authenticate(learner)
        with override_settings(AI_LAB_USER_IDS={str(learner.pk)}):
            self.assertFalse(self.client.get("/api/v1/ai-lab/status/").data["enabled"])

    def test_soft_time_limit_failure_retries_settle_on_a_fresh_connection(self):
        # A Celery soft time limit interrupts the running query and leaves the
        # worker connection aborted; settlement used to raise ProgrammingError
        # inside views.finish, so the user stayed on a paid "running" search.
        from django.db import ProgrammingError
        identifier = self.submit().data["job_id"]
        outcomes = []

        def settle(job_id, *, outcome="", **kwargs):
            outcomes.append(outcome)
            if len(outcomes) == 1:
                raise ProgrammingError("current transaction is aborted")
            return None

        with patch.object(views, "answer", side_effect=RuntimeError("SoftTimeLimitExceeded")), \
                patch.object(views, "close_old_connections"), \
                patch.object(runner, "close_old_connections"), \
                patch.object(views, "reset_database_connection") as reset, \
                patch("apps.ai_wallet.services.settle", side_effect=settle):
            runner.execute(identifier)
        self.assertGreaterEqual(reset.call_count, 1)
        self.assertEqual(outcomes[:2], ["failed", "failed"])
        result = jobs.read(identifier, self.user.pk)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["error"]["code"], "EXPERIMENT_FAILED")
        self.assertEqual(SearchRun.objects.get(pk=identifier).status, "failed")


@override_settings(AI_LAB_EVENT_REDIS_URL="", ENVIRONMENT="local")
class EventJournalTests(SimpleTestCase):
    def test_search_and_indexing_queues_have_independent_broker_routes(self):
        from config.celery import app
        for name in ["ai_search","ai_indexing"]:
            queue=app.amqp.queues[name]
            self.assertEqual(queue.exchange.name,name)
            self.assertEqual(queue.routing_key,name)

    def test_events_replay_after_sequence_and_never_include_credential_strings(self):
        identifier = uuid4()
        self.assertEqual(events.append(identifier, {"type": "heartbeat"}), 1)
        self.assertEqual(events.append(identifier, {"type": "heartbeat"}), 2)
        self.assertEqual([r["sequence"] for r in events.read(identifier, 1, block_ms=0)], [2])
        with self.assertRaisesMessage(ProviderError, "UNSAFE_SEARCH_EVENT"):
            events.append(identifier, {"secret": "sk-" + "x" * 30})
        self.assertEqual(events.last_sequence(identifier), 2)

    @override_settings(ENVIRONMENT="production", RUNNING_TESTS=False)
    def test_production_never_silently_uses_an_in_process_journal(self):
        with self.assertRaisesMessage(ProviderError, "SEARCH_EVENT_STORE_REQUIRED"):
            events.append(uuid4(), {"type": "heartbeat"})
