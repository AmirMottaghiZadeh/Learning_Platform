"""Chat threads: each one answers from its own turns, and a new one from none."""
from unittest.mock import patch
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.cache import caches
from django.test import TestCase, override_settings
from rest_framework.test import APIClient

from . import job_store, runner, views
from .models import SearchConversation, SearchRun

TEST_CACHES = {name: {"BACKEND": "django.core.cache.backends.locmem.LocMemCache", "LOCATION": f"conversations-{name}"}
               for name in ["default", "throttle", "ai_lab"]}


@override_settings(CACHES=TEST_CACHES, AI_LAB_ENABLED=True, AI_LAB_SEARCH_ENGINE="hybrid",
                   AI_LAB_EVENT_REDIS_URL="", AI_LAB_EXECUTOR="thread", ENVIRONMENT="local",
                   AI_LAB_FEEDBACK_ENABLED=False, AI_LAB_STREAM_ANSWER_DRAFTS=False)
class ConversationTests(TestCase):
    def setUp(self):
        caches["throttle"].clear()
        self.user = get_user_model().objects.create_user("conversation-owner", is_staff=True, is_superuser=True)
        self.other = get_user_model().objects.create_user("conversation-other", is_staff=True, is_superuser=True)
        self.client = APIClient()
        self.client.force_authenticate(self.user)
        self.enqueue = patch.object(views._executor, "submit").start()
        self.addCleanup(patch.stopall)

    def turn(self, conversation, question, status="complete", owner=None):
        return SearchRun.objects.create(owner=owner or self.user, conversation=conversation, client_id=str(uuid4()),
            status=status, payload_digest="test", encrypted_payload=job_store.encode(
                {"question": question, "model": "luna", "sources": ["uptodate"]}))

    def ask(self, question, **extra):
        return self.client.post("/api/v1/ai-lab/ask/", {"question": question, "model": "luna",
            "sources": ["uptodate"], "request_id": str(uuid4()), **extra}, format="json")

    def test_history_comes_only_from_the_named_thread_and_oldest_first(self):
        first = SearchConversation.objects.create(owner=self.user, title="میگرن")
        second = SearchConversation.objects.create(owner=self.user, title="پسوریازیس")
        for question in ["سؤال یک", "سؤال دو", "سؤال سه", "سؤال چهار", "سؤال پنج"]:
            self.turn(first, question)
        self.turn(second, "سؤال موضوع دیگر")
        self.assertEqual(runner.conversation_history(first), ["سؤال دو", "سؤال سه", "سؤال چهار", "سؤال پنج"])
        self.assertEqual(runner.conversation_history(second), ["سؤال موضوع دیگر"])

    def test_an_ask_without_a_thread_starts_one_and_returns_its_id(self):
        response = self.ask("سؤال تازه در چت جدید")
        self.assertEqual(response.status_code, 202)
        conversation = SearchConversation.objects.get(pk=response.data["conversation_id"])
        self.assertEqual(conversation.owner, self.user)
        self.assertEqual(conversation.title, "سؤال تازه در چت جدید")
        self.assertEqual(SearchRun.objects.get(conversation=conversation).status, "queued")

    def test_a_follow_up_inherits_the_thread_history_server_side(self):
        conversation = SearchConversation.objects.create(owner=self.user, title="میگرن")
        self.turn(conversation, "پرسش قبلی همین گفت‌وگو")
        caches["throttle"].clear()
        response = self.ask("پرسش پیگیری", conversation_id=str(conversation.pk), history=[])
        self.assertEqual(response.status_code, 202)
        run = SearchRun.objects.filter(conversation=conversation).order_by("-created_at").first()
        self.assertEqual(job_store.decode(run.encrypted_payload)["history"], ["پرسش قبلی همین گفت‌وگو"])

    def test_another_accounts_thread_is_not_readable_or_usable(self):
        foreign = SearchConversation.objects.create(owner=self.other, title="خصوصی")
        self.assertEqual(self.ask("پرسش", conversation_id=str(foreign.pk)).status_code, 404)
        self.assertEqual(self.client.get(f"/api/v1/ai-lab/conversations/{foreign.pk}/").status_code, 404)
        self.assertEqual(SearchConversation.objects.filter(pk=foreign.pk).count(), 1)

    def test_list_detail_rename_and_delete(self):
        conversation = SearchConversation.objects.create(owner=self.user, title="عنوان اول")
        self.turn(conversation, "سؤال داخل گفت‌وگو")
        SearchConversation.objects.create(owner=self.other, title="مال حساب دیگر")
        listing = self.client.get("/api/v1/ai-lab/conversations/")
        self.assertEqual(listing.status_code, 200)
        self.assertEqual([row["title"] for row in listing.data["results"]], ["عنوان اول"])
        self.assertEqual(listing.data["results"][0]["message_count"], 1)
        detail = self.client.get(f"/api/v1/ai-lab/conversations/{conversation.pk}/")
        self.assertEqual([turn["question"] for turn in detail.data["turns"]], ["سؤال داخل گفت‌وگو"])
        renamed = self.client.patch(f"/api/v1/ai-lab/conversations/{conversation.pk}/",
                                    {"title": "عنوان تازه"}, format="json")
        self.assertEqual(renamed.data["title"], "عنوان تازه")
        self.assertEqual(self.client.delete(f"/api/v1/ai-lab/conversations/{conversation.pk}/").status_code, 204)
        # The account's search history survives losing the grouping.
        self.assertEqual(SearchRun.objects.filter(owner=self.user).count(), 1)
        self.assertIsNone(SearchRun.objects.get(owner=self.user).conversation_id)
