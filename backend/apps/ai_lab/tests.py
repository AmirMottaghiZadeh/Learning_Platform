from datetime import timedelta
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time
from types import SimpleNamespace
from unittest.mock import MagicMock, patch
from urllib.error import HTTPError
from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.cache import caches
from django.test import SimpleTestCase, TestCase, override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.core.exceptions import PlatformAPIError
from apps.uptodate import services as utd
from apps.uptodate.tests import _make_snapshot, _add_concept_snapshot
from . import job_store, jobs, passages, provider, provider_store, services, streaming, telemetry, views, warmup, workflow
from .models import SearchRun

QUOTE = "This is an original reference passage describing the population and intervention with its qualifications."


def passage(n=1):
    return passages.Passage(f"P{n}", "10", "Reference title", "Treatment", QUOTE,
        {"screen": "uptodateArticle", "params": {"id": "10", "searchAnchor": "utd-" + "a" * 32,
         "searchContentHash": "b" * 64}}, "b" * 64)


@override_settings(AI_LAB_MODEL="gpt-6-luna", AI_LAB_API_KEY="", AI_LAB_REASONING_EFFORT=None,
                   AI_LAB_LUNA_API_KEY="test-placeholder",
                   AI_LAB_CREDENTIALS_FILE="", AI_LAB_BASE_URL="https://api.gapgpt.app/v1", AI_LAB_LUNA_REASONING_EFFORT="low",
                   AI_LAB_RESPONSE_MODEL_ALIASES=())
class ProviderTests(SimpleTestCase):
    def response(self, value):
        opener = MagicMock()
        opener.open.return_value.__enter__.return_value.read.return_value = json.dumps(value).encode()
        return opener

    def test_provider_error_never_exposes_body_or_authorization(self):
        error = HTTPError("https://api.gapgpt.app", 500, "sensitive upstream error", {}, None)
        with patch.object(provider, "build_opener") as factory:
            factory.return_value.open.side_effect = error
            with self.assertRaises(provider.ProviderError) as raised:
                provider.call("luna", {})
        self.assertEqual(str(raised.exception), "PROVIDER_HTTP_ERROR")
        self.assertEqual(raised.exception.status, 500)

    def test_refuses_http_and_redirects(self):
        with override_settings(AI_LAB_BASE_URL="http://localhost/v1"), patch.object(provider, "build_opener") as opener:
            with self.assertRaisesMessage(provider.ProviderError, "INVALID_PROVIDER_URL"):
                provider.call("luna", {})
            opener.assert_not_called()
        self.assertIsNone(provider.NoRedirect().redirect_request(None))

    @override_settings(AI_LAB_MODEL="provider/model-name", AI_LAB_API_KEY="other-provider-credential",
                       AI_LAB_REASONING_EFFORT="")
    def test_custom_provider_base_url_controls_the_actual_chat_request(self):
        for base in ("https://provider.example/custom/v1", " https://provider.example/custom/v1/ "):
            response = self.response({"model": "provider/model-name", "choices": [
                {"message": {"content": '{"ok":true}'}, "finish_reason": "stop"}]})
            with self.subTest(base=base), override_settings(AI_LAB_BASE_URL=base), patch.object(provider, "build_opener", return_value=response):
                result, meta = provider.chat("luna", "Return JSON", {})
            sent = response.open.call_args.args[0]
            self.assertEqual(sent.full_url, "https://provider.example/custom/v1/chat/completions")
            self.assertEqual(sent.get_header("Authorization"), "Bearer other-provider-credential")
            self.assertEqual(json.loads(sent.data)["model"], "provider/model-name")
            self.assertNotIn("reasoning_effort", json.loads(sent.data))
            self.assertEqual(result, {"ok": True})
            self.assertEqual(meta["model"], "provider/model-name")

    def test_invalid_provider_urls_are_rejected_before_sending_credentials(self):
        for base in ("", "https:///v1", "https://provider.example:invalid/v1",
                     "https://provider.example:0/v1", "https://provider.example:65536/v1",
                     "https://user:password@provider.example/v1", "https://provider.example/v1?key=value",
                     "https://provider.example/v1#fragment", "https://provider.example/\nv1"):
            with self.subTest(base=base), override_settings(AI_LAB_BASE_URL=base), patch.object(provider, "build_opener") as opener:
                with self.assertRaisesMessage(provider.ProviderError, "INVALID_PROVIDER_URL"):
                    provider.call("luna", {})
                opener.assert_not_called()

    def test_rejects_credential_echo_and_wrong_model(self):
        for value, code in [({"output": "test-placeholder"}, "UNSAFE_PROVIDER_RESPONSE"),
                            ({"model": "other-model"}, "MODEL_MISMATCH")]:
            with patch.object(provider, "build_opener", return_value=self.response(value)):
                with self.assertRaisesMessage(provider.ProviderError, code):
                    provider.call("luna", {})

    def test_metadata_records_reported_model_and_only_numeric_usage(self):
        value = {"model": "gpt-6-luna", "usage": {"prompt_tokens": 12, "other": "private"}}
        with patch.object(provider, "build_opener", return_value=self.response(value)):
            _, meta = provider.call("luna", {})
        self.assertEqual(meta["reported_model"], "gpt-6-luna")
        self.assertEqual(meta["usage"], {"prompt_tokens": 12})

    @override_settings(AI_LAB_MODEL="GPT-6-Luna", AI_LAB_RESPONSE_MODEL_ALIASES=("openai/gpt-6-luna",))
    def test_explicit_gateway_alias_preserves_outbound_model_and_rejects_other_families(self):
        for reported in ("openai/gpt-6-luna", "openai/gpt-6-luna-2026-11-10", "GPT-6-Luna"):
            response = self.response({"model": reported})
            with self.subTest(reported=reported), patch.object(provider, "build_opener", return_value=response):
                _, meta = provider.call("luna", {})
            self.assertEqual(json.loads(response.open.call_args.args[0].data)["model"], "GPT-6-Luna")
            self.assertEqual(meta["reported_model"], reported)
        for reported in ("openai/other-model", "other/gpt-6-luna", "openai/gpt-6-luna-other"):
            with self.subTest(reported=reported), patch.object(provider, "build_opener", return_value=self.response({"model": reported})):
                with self.assertRaisesMessage(provider.ProviderError, "MODEL_MISMATCH"):
                    provider.call("luna", {})

    def test_gateway_alias_requires_explicit_configuration(self):
        with patch.object(provider, "build_opener", return_value=self.response({"model": "openai/gpt-6-luna"})):
            with self.assertRaisesMessage(provider.ProviderError, "MODEL_MISMATCH"):
                provider.call("luna", {})

    def test_invalid_response_alias_configuration_never_sends_a_paid_request(self):
        for aliases in ("openai/gpt-6-luna", (None,), ("bad model",), ("*",), ("x" * 121,), tuple(str(i) for i in range(17))):
            with self.subTest(aliases=aliases), override_settings(AI_LAB_RESPONSE_MODEL_ALIASES=aliases), patch.object(provider, "build_opener") as opener:
                with self.assertRaisesMessage(provider.ProviderError, "INVALID_RESPONSE_MODEL_CONFIGURATION"):
                    provider.call("luna", {})
            opener.assert_not_called()

    def test_external_credentials_require_private_permissions(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "credentials"
            path.write_text("pharmenta_luna:\nsk-" + "c" * 24)
            with override_settings(AI_LAB_LUNA_API_KEY="", AI_LAB_CREDENTIALS_FILE=str(path)):
                os.chmod(path, 0o644)
                with self.assertRaisesMessage(provider.ProviderError, "CREDENTIAL_FILE_PERMISSIONS"):
                    provider.credentials()
                os.chmod(path, 0o600)
                self.assertEqual(set(provider.credentials()), {"luna"})
                self.assertTrue(all(provider.credentials().values()))
                with override_settings(AI_LAB_LUNA_API_KEY="environment-credential"):
                    self.assertEqual(provider.credentials()["luna"], "environment-credential")

    def test_luna_uses_its_own_credential_and_never_falls_back_to_another_label(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "credentials"
            path.write_text("pharmenta_deepseek:\nsk-" + "b" * 24)
            path.chmod(0o600)
            with override_settings(AI_LAB_LUNA_API_KEY="", AI_LAB_CREDENTIALS_FILE=str(path)), patch.object(provider, "build_opener") as opener:
                with self.assertRaisesMessage(provider.ProviderError, "KEY_NOT_CONFIGURED"):
                    provider.call("luna", {})
                opener.assert_not_called()

    def test_luna_only_file_configures_only_luna_and_reads_replaced_key(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "credentials"
            first, second = "sk-" + "c" * 24, "sk-" + "d" * 24
            path.write_text("pharmenta_luna:\n" + first)
            path.chmod(0o600)
            with override_settings(AI_LAB_LUNA_API_KEY="",
                                   AI_LAB_CREDENTIALS_FILE=str(path)):
                self.assertEqual(provider.credentials(), {"luna": first})
                path.write_text("pharmenta_luna:\n" + second)
                self.assertEqual(provider.credentials(), {"luna": second})

    def test_private_dotenv_credentials_work_before_the_model_setting(self):
        key = "sk-" + "c" * 24
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "credentials"
            with override_settings(AI_LAB_LUNA_API_KEY="", AI_LAB_CREDENTIALS_FILE=str(path)):
                for value in (key, f'"{key}"', f"'{key}'", f'"{key}" # private'):
                    with self.subTest(value=value):
                        path.write_text("AI_LAB_ENABLED=True\nAI_LAB_BASE_URL=https://unused.example/v1\n"
                                        f"export AI_LAB_API_KEY={value}\nAI_LAB_REASONING_EFFORT=high\n"
                                        "AI_LAB_MODEL=other-model\n")
                        path.chmod(0o600)
                        self.assertEqual(provider.credentials(), {"luna": key})
                        self.assertEqual(provider.configured_models(), {"luna": "gpt-6-luna"})
                        self.assertEqual(provider.settings.AI_LAB_BASE_URL, "https://api.gapgpt.app/v1")
                        with override_settings(AI_LAB_API_KEY="environment-credential"):
                            self.assertEqual(provider.credentials(), {"luna": "environment-credential"})

    def test_private_dotenv_ignores_credentials_for_other_models(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "credentials"
            path.write_text("AI_LAB_DEEPSEEK_API_KEY=sk-" + "d" * 24 + "\nAI_LAB_MODEL=gpt-6-luna\n")
            path.chmod(0o600)
            with override_settings(AI_LAB_LUNA_API_KEY="", AI_LAB_CREDENTIALS_FILE=str(path)):
                self.assertFalse(provider.credentials()["luna"])

    def test_private_dotenv_prefers_generic_key_over_legacy_alias(self):
        key, old_key = "sk-" + "c" * 24, "sk-" + "d" * 24
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "credentials"
            path.write_text(f"AI_LAB_LUNA_API_KEY={old_key}\nAI_LAB_API_KEY={key}\n")
            path.chmod(0o600)
            with override_settings(AI_LAB_LUNA_API_KEY="", AI_LAB_CREDENTIALS_FILE=str(path)):
                self.assertEqual(provider.credentials(), {"luna": key})

    def test_luna_sends_compatible_parameters_with_low_reasoning_and_no_model_substitution(self):
        response = self.response({"model": "gpt-6-luna", "choices": [
            {"message": {"content": '{"queries":["nocturnal enuresis"]}'}, "finish_reason": "stop"}]})
        with patch.object(provider, "build_opener", return_value=response):
            result, meta = provider.chat("luna", "Return JSON", {"question": "سؤال"}, 700)
        self.assertEqual(result["queries"], ["nocturnal enuresis"])
        self.assertEqual(meta["model"], "gpt-6-luna")
        request = response.open.call_args.args[0]
        self.assertEqual(request.full_url, "https://api.gapgpt.app/v1/chat/completions")
        sent = json.loads(request.data)
        self.assertEqual(sent["model"], "gpt-6-luna")
        self.assertEqual(sent["reasoning_effort"], "low")
        self.assertEqual(sent["max_completion_tokens"], 700)
        self.assertNotIn("max_tokens", sent)
        self.assertNotIn("temperature", sent)

    def test_luna_rejects_an_upstream_response_from_a_different_model(self):
        with patch.object(provider, "build_opener", return_value=self.response({"model": "other-model"})):
            with self.assertRaisesMessage(provider.ProviderError, "MODEL_MISMATCH"):
                provider.call("luna", {})

    def test_global_deadline_prevents_another_provider_call(self):
        token = provider.deadline.set(0)
        try:
            with patch.object(provider, "build_opener") as opener:
                with self.assertRaisesMessage(provider.ProviderError, "EXPERIMENT_TIMEOUT"):
                    provider.call("luna", {})
                opener.assert_not_called()
        finally:
            provider.deadline.reset(token)

    def test_truncated_output_retries_with_more_output_capacity(self):
        short = self.response({"model": "gpt-6-luna", "choices": [
            {"message": {"content": ""}, "finish_reason": "length"}]})
        complete = self.response({"model": "gpt-6-luna", "choices": [
            {"message": {"content": '{"supported": ["P1"]}'}, "finish_reason": "stop"}]})
        with patch.object(provider, "build_opener", side_effect=[short, complete]):
            result, _ = provider.chat("luna", "Return JSON", {}, 650)
        self.assertEqual(result, {"supported": ["P1"]})
        first = json.loads(short.open.call_args.args[0].data)
        second = json.loads(complete.open.call_args.args[0].data)
        self.assertGreater(second["max_completion_tokens"], first["max_completion_tokens"])
        self.assertEqual(first["reasoning_effort"], "low")
        self.assertEqual(second["reasoning_effort"], "low")

    def test_removed_models_never_reach_the_provider(self):
        with patch.object(provider, "build_opener") as opener:
            for model in ("gemma", "deepseek"):
                with self.assertRaisesMessage(provider.ProviderError, "MODEL_NOT_SUPPORTED"):
                    provider.call(model, {})
                with self.assertRaisesMessage(provider.ProviderError, "MODEL_NOT_SUPPORTED"):
                    provider.chat(model, "Return JSON", {})
        opener.assert_not_called()

    def test_provider_request_model_is_pinned_to_luna(self):
        response = self.response({"model": "gpt-6-luna"})
        with patch.object(provider, "build_opener", return_value=response):
            provider.call("luna", {"model": "other-model"})
        self.assertEqual(json.loads(response.open.call_args.args[0].data)["model"], "gpt-6-luna")

    def test_reasoning_effort_comes_from_server_settings_and_invalid_values_make_no_request(self):
        response = self.response({"model": "gpt-6-luna", "choices": [
            {"message": {"content": '{"ok":true}'}, "finish_reason": "stop"}]})
        with override_settings(AI_LAB_LUNA_REASONING_EFFORT="high"), patch.object(provider, "build_opener", return_value=response):
            provider.chat("luna", "Return JSON", {}, 700)
        self.assertEqual(json.loads(response.open.call_args.args[0].data)["reasoning_effort"], "high")
        with override_settings(AI_LAB_LUNA_REASONING_EFFORT="invalid"), patch.object(provider, "build_opener") as opener:
            with self.assertRaisesMessage(provider.ProviderError, "INVALID_REASONING_EFFORT"):
                provider.chat("luna", "Return JSON", {})
            opener.assert_not_called()

    @override_settings(AI_LAB_MODEL="configured-model", AI_LAB_API_KEY="generic-credential",
                       AI_LAB_REASONING_EFFORT=" HIGH ")
    def test_server_configuration_controls_request_credentials_reasoning_and_metadata(self):
        response = self.response({"model": "configured-model-2026-11-10", "choices": [
            {"message": {"content": '{"ok":true}'}, "finish_reason": "stop"}]})
        with patch.object(provider, "build_opener", return_value=response):
            result, meta = provider.chat("luna", "Return JSON", {}, 700)
        sent = response.open.call_args.args[0]
        self.assertEqual(result, {"ok": True})
        self.assertEqual(json.loads(sent.data)["model"], "configured-model")
        self.assertEqual(json.loads(sent.data)["reasoning_effort"], "high")
        self.assertEqual(sent.get_header("Authorization"), "Bearer generic-credential")
        self.assertEqual(meta["model"], "configured-model")
        self.assertEqual(meta["reported_model"], "configured-model-2026-11-10")

    @override_settings(AI_LAB_MODEL="configured-model")
    def test_custom_model_is_pinned_and_luna_is_no_longer_an_accepted_response(self):
        response = self.response({"model": "configured-model"})
        with patch.object(provider, "build_opener", return_value=response):
            provider.call("luna", {"model": "gpt-6-luna"})
        self.assertEqual(json.loads(response.open.call_args.args[0].data)["model"], "configured-model")
        for reported in ("gpt-6-luna", "configured-model-other", "other/configured-model"):
            with self.subTest(reported=reported), patch.object(provider, "build_opener", return_value=self.response({"model": reported})):
                with self.assertRaisesMessage(provider.ProviderError, "MODEL_MISMATCH"):
                    provider.chat("luna", "Return JSON", {})

    def test_invalid_server_model_never_reaches_provider(self):
        for model in ("", "bad model", "bad\nmodel", "x" * 121):
            with self.subTest(model=model), override_settings(AI_LAB_MODEL=model), patch.object(provider, "build_opener") as opener:
                with self.assertRaisesMessage(provider.ProviderError, "INVALID_MODEL_CONFIGURATION"):
                    provider.call("luna", {})
                opener.assert_not_called()

    @override_settings(AI_LAB_REASONING_EFFORT="")
    def test_empty_reasoning_setting_omits_parameter_instead_of_using_legacy_value(self):
        response = self.response({"model": "gpt-6-luna", "choices": [
            {"message": {"content": '{"ok":true}'}, "finish_reason": "stop"}]})
        with patch.object(provider, "build_opener", return_value=response):
            provider.chat("luna", "Return JSON", {})
        self.assertNotIn("reasoning_effort", json.loads(response.open.call_args.args[0].data))


class GroundingTests(SimpleTestCase):
    def setUp(self):
        network = patch.object(provider, "build_opener", side_effect=AssertionError("Unexpected live provider call"))
        network.start()
        self.addCleanup(network.stop)

    @patch("apps.ai_lab.hybrid_agent.answer_hybrid")
    def test_retired_models_and_other_sources_never_make_provider_calls(self, answer):
        for model, sources in [("jev", ["uptodate"]), ("glm", ["uptodate"]), ("gemma", ["uptodate"]), ("deepseek", ["uptodate"]), ("luna", ["medscape"])]:
            with self.assertRaises(provider.ProviderError):
                services.answer("سؤال", model, sources, [], None)
        answer.assert_not_called()











class WorkflowTests(SimpleTestCase):
    def test_related_drug_topic_is_inserted_after_its_directory(self):
        base = {"part_index": 0, "question_fa": "پرسش"}
        state = workflow.apply_event([], {**base, "type": "titles", "query": "drug", "articles": [
            {"id": "112290", "title": "Drug directory"}, {"id": "14688", "title": "Related adult topic"}]})
        event = {**base, "type": "related_topics", "article_id": "112290", "articles": [{"id": "8786", "title": "Drug monograph"}]}
        state = workflow.apply_event(state, event)
        state = workflow.apply_event(state, event)
        self.assertEqual([item["id"] for item in state[0]["titles"]], ["112290", "8786", "14688"])
        self.assertEqual(state[0]["titles"][1]["related_to"], "112290")

    def test_metadata_is_ordered_deduplicated_bounded_and_contains_no_paragraph_or_reasoning(self):
        base = {"part_index": 0, "question_fa": "پرسش"}
        state = workflow.apply_event([], {**base, "type": "titles", "query": "concept", "articles": [
            {"id": "10", "title": "First", "text": "private text"}, {"id": "20", "title": "Second"}]})
        state = workflow.apply_event(state, {**base, "type": "titles", "query": "concept", "articles": [
            {"id": "10", "title": "Duplicate"}]})
        self.assertEqual(state[0]["titles"], [{"id": "10", "title": "First"}, {"id": "20", "title": "Second"}])
        state = workflow.apply_event(state, {**base, "type": "article", "article_id": "10", "title": "First"})
        state = workflow.apply_event(state, {**base, "type": "sections", "article_id": "10", "paragraph_count": 13,
            "sections": [{"id": "T2", "heading": "Drug therapy", "text": "private text"}, {"id": "T1", "heading": "Recommendations"}],
            "reasoning_content": "private reasoning"})
        self.assertEqual([row["id"] for row in state[0]["articles"][0]["sections"]], ["T2", "T1"])
        self.assertNotIn("private", json.dumps(state))
        state = workflow.apply_event(state, {**base, "type": "titles", "query": "alias",
            "articles": [{"id": str(i), "title": "Reference"} for i in range(200)]})
        self.assertEqual(len(state[0]["titles"]), 120)


class WarmupTests(SimpleTestCase):
    @override_settings(AI_LAB_ENABLED=True, AI_LAB_PREWARM_ENABLED=False)
    @patch.object(warmup.utd, "search_page")
    def test_disabled_warmup_does_no_reference_io(self, search):
        self.assertFalse(warmup.warm_search())
        search.assert_not_called()

    @override_settings(AI_LAB_ENABLED=True, AI_LAB_PREWARM_ENABLED=True)
    @patch.object(warmup.utd, "is_available", return_value=True)
    @patch.object(warmup.utd, "search_page")
    @patch.object(provider, "build_opener", side_effect=AssertionError("Warmup must never call a paid model"))
    def test_warmup_uses_only_canonical_search_and_sanitizes_failures(self, opener, search, available):
        self.assertTrue(warmup.warm_search())
        search.assert_called_once_with("nocturnal enuresis", limit=30, offset=0, section="")
        search.side_effect = RuntimeError("private connection details")
        with self.assertLogs(warmup.logger, level="WARNING") as logs:
            self.assertFalse(warmup.warm_search())
        self.assertNotIn("private connection details", " ".join(logs.output))
        opener.assert_not_called()


class CanonicalSearchTests(SimpleTestCase):
    @patch.object(passages, "require_feature")
    @patch.object(passages.utd, "is_available", return_value=True)
    @patch.object(passages.utd, "search_page")
    def test_normal_search_query_rank_and_tag_only_results_are_preserved(self, search, available, access):
        search.return_value = {"total": 2, "terms": ["alias"], "corrected": "", "results": [
            {"id": "tag-only", "title": "Title without query words", "sections": ["Pediatrics"]},
            {"id": "direct", "title": "Alias treatment", "sections": ["Medicine"]}]}
        audit = {}
        result = passages.search_articles(["alias treatment"], None, audit)
        search.assert_called_once_with("alias treatment", limit=30, offset=0, section="")
        self.assertEqual([row["id"] for row in result], ["tag-only", "direct"])
        self.assertEqual(audit["search_engine"], "uptodate.search_page")

    @patch.object(passages, "require_feature", side_effect=PlatformAPIError("Denied", status_code=402))
    @patch.object(passages.utd, "search_page")
    def test_denied_source_is_not_read(self, search, access):
        with self.assertRaises(PlatformAPIError):
            passages.search_articles(["enuresis"], None, {})
        search.assert_not_called()


class TaggedSourceIntegrationTests(TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.addCleanup(utd.close_all)
        _make_snapshot(tmp.name)
        _add_concept_snapshot(tmp.name)
        with sqlite3.connect(Path(tmp.name) / "search.db") as db:
            db.execute("INSERT INTO query VALUES (?,?,?)", (99, "reference alias", 100))
            db.execute("INSERT INTO query_topic VALUES (?,?,?,?,?)", (99, "140619", "140619", "", ""))
        self.settings = override_settings(UPTODATE_DB_DIR=tmp.name, UPTODATE_MYSQL_URL="")
        self.settings.enable()
        self.addCleanup(self.settings.disable)
        utd.close_all()
        self.user = get_user_model().objects.create_superuser("tagged-lab-admin")

    def test_tag_only_result_matches_normal_app_search(self):
        normal = utd.search_page("reference alias", limit=30)
        audit = {}
        result = passages.search_articles(["reference alias"], SimpleNamespace(user=self.user), audit)
        self.assertEqual([row["id"] for row in result], [row["id"] for row in normal["results"]])
        self.assertEqual(result[0]["id"], "140619")
        self.assertNotIn("alias", result[0]["title"].lower())


@override_settings(AI_LAB_ENABLED=True, AI_LAB_USER_IDS=set(), AI_LAB_MODEL="gpt-6-luna",
                   AI_LAB_EXECUTOR="thread")
class ApiTests(TestCase):
    def setUp(self):
        caches["throttle"].clear()
        self.client = APIClient()
        self.admin = get_user_model().objects.create_user("lab-admin", is_staff=True, is_superuser=True)
        self.learner = get_user_model().objects.create_user("lab-user")
        self.client.force_authenticate(self.admin)
        self.payload = {"question": "پرسش از منابع", "model": "luna", "sources": ["uptodate"]}

    def test_flag_authentication_and_allowlist(self):
        self.client.force_authenticate(None)
        self.assertIn(self.client.get("/api/v1/ai-lab/status/").status_code, [401, 403])
        self.client.force_authenticate(self.admin)
        with override_settings(AI_LAB_ENABLED=False):
            self.assertFalse(self.client.get("/api/v1/ai-lab/status/").data["enabled"])
            self.assertEqual(self.client.post("/api/v1/ai-lab/ask/", self.payload).status_code, 403)
        self.client.force_authenticate(self.learner)
        self.assertFalse(self.client.get("/api/v1/ai-lab/status/").data["enabled"])
        with override_settings(AI_LAB_USER_IDS={str(self.learner.pk)}):
            self.assertTrue(self.client.get("/api/v1/ai-lab/status/").data["enabled"])

    @patch.object(views._executor, "submit")
    def test_luna_is_advertised_and_admitted_as_a_real_job_model(self, submit):
        self.assertEqual(self.client.get("/api/v1/ai-lab/status/").data["models"], {"luna": "gpt-6-luna"})
        response = self.client.post("/api/v1/ai-lab/ask/", {**self.payload, "model": "luna"}, format="json")
        self.assertEqual(response.status_code, 202)
        # The worker receives the job id; the accepted payload is stored with
        # the run.
        run = SearchRun.objects.get(pk=submit.call_args.args[1])
        self.assertEqual(job_store.decode(run.encrypted_payload)["model"], "luna")
        active = self.client.get("/api/v1/ai-lab/active/").data["active_job"]
        self.assertEqual(active["model"], "luna")

    @override_settings(AI_LAB_MODEL="configured-model", AI_LAB_SEARCH_ENGINE="hybrid",
                       BILLING_ENFORCEMENT_ENABLED=False)
    @patch("apps.ai_wallet.services.billing_enabled", return_value=False)
    @patch("apps.ai_wallet.services.start_search", return_value=None)
    @patch.object(views._executor, "submit")
    def test_configured_upstream_model_does_not_require_a_new_frontend_alias(self, submit, start_search, billing):
        self.assertEqual(self.client.get("/api/v1/ai-lab/status/").data["models"], {"luna": "configured-model"})
        response = self.client.post("/api/v1/ai-lab/ask/", self.payload, format="json")
        self.assertEqual(response.status_code, 202)
        run = SearchRun.objects.get(pk=submit.call_args.args[1])
        self.assertEqual(job_store.decode(run.encrypted_payload)["model"], "luna")
        self.assertEqual(self.client.get("/api/v1/ai-lab/active/").data["active_job"]["model"], "luna")

    @patch.object(views._executor, "submit")
    def test_job_is_private_no_store_and_single_active_request(self, submit):
        response = self.client.post("/api/v1/ai-lab/ask/", self.payload, format="json")
        self.assertEqual(response.status_code, 202)
        self.assertIn("no-store", response["Cache-Control"])
        submit.assert_called_once()
        job_id = response.data["job_id"]
        self.assertEqual(self.client.get(f"/api/v1/ai-lab/results/{job_id}/").data["status"], "running")
        self.assertEqual(self.client.post("/api/v1/ai-lab/ask/", self.payload).status_code, 429)
        self.client.force_authenticate(self.learner)
        with override_settings(AI_LAB_USER_IDS={str(self.learner.pk)}):
            self.assertEqual(self.client.get(f"/api/v1/ai-lab/results/{job_id}/").status_code, 404)

    @patch.object(views._executor, "submit")
    def test_api_key_text_and_arbitrary_sources_or_models_are_rejected(self, submit):
        for values in [{"question": "sk-" + "x" * 25}, {"history": ["sk-" + "x" * 25]},
                       {"model": "other-model"}, {"model": "jev"}, {"model": "glm"}, {"model": "gemma"}, {"model": "deepseek"},
                       {"sources": ["internet"]}, {"sources": ["medscape"]}]:
            self.assertEqual(self.client.post("/api/v1/ai-lab/ask/", {**self.payload, **values}, format="json").status_code, 400)
        submit.assert_not_called()

    @patch.object(views, "answer")
    @patch.object(views, "close_old_connections")
    def test_background_failure_releases_locks_and_has_sanitized_public_error(self, close_connections, answer):
        answer.side_effect = provider.ProviderError("PROVIDER_HTTP_ERROR", 500)
        job = str(uuid4())
        cache = caches["throttle"]
        cache.set("ai-lab:slot:0", job)
        cache.set(f"ai-lab:user:{self.admin.pk}", job)
        cache.set(f"ai-lab:job:{job}", {"user_id": self.admin.pk, "status": "running", "stage": "starting",
            "created_at": time.time(), "heartbeat_at": time.time(), **self.payload})
        views._run(job, self.admin, {**self.payload, "history": []}, "ai-lab:slot:0")
        result = cache.get(f"ai-lab:job:{job}")
        self.assertEqual(result["error"], {"code": "PROVIDER_HTTP_ERROR", "provider_status": 500, "model": "gpt-6-luna"})
        self.assertEqual(result["metrics"]["outcome"], "failed")
        self.assertIsNone(result["metrics"]["final_answer_ms"])
        public = self.client.get(f"/api/v1/ai-lab/results/{job}/").data
        self.assertEqual(public["metrics"], result["metrics"])
        self.assertIsNone(cache.get("ai-lab:slot:0"))
        self.assertIsNone(cache.get(f"ai-lab:user:{self.admin.pk}"))

    @patch.object(views._executor, "submit")
    @patch.object(views, "close_old_connections")
    @patch.object(views, "answer")
    def test_internal_failure_has_a_safe_job_and_stage_log_without_disclosing_its_message(self, answer, close_connections, submit):
        private = "private-provider-message-and-credential"
        def fail(*args, **kwargs):
            args[5]("answering")
            raise ValueError(private)
        answer.side_effect = fail
        job_id = self.client.post("/api/v1/ai-lab/ask/", self.payload, format="json").data["job_id"]
        record = caches["throttle"].get(f"ai-lab:job:{job_id}")
        with self.assertLogs(telemetry.logger, level="WARNING") as logs:
            views._run(job_id, self.admin, {**self.payload, "history": []}, record["slot"])
        result = self.client.get(f"/api/v1/ai-lab/results/{job_id}/").data
        self.assertEqual(result["error"]["code"], "EXPERIMENT_FAILED")
        self.assertNotIn(private, json.dumps(result))
        self.assertIn(job_id, " ".join(logs.output))
        self.assertIn('"stage":"answering"', " ".join(logs.output))
        self.assertNotIn(private, " ".join(logs.output))

    @patch.object(views._executor, "submit")
    def test_reload_can_recover_own_running_question_without_another_submission(self, submit):
        response = self.client.post("/api/v1/ai-lab/ask/", self.payload, format="json")
        active = self.client.get("/api/v1/ai-lab/active/")
        self.assertIn("no-store", active["Cache-Control"])
        self.assertEqual(active.data["active_job"]["job_id"], response.data["job_id"])
        self.assertEqual(active.data["active_job"]["question"], self.payload["question"])
        self.assertNotIn("heartbeat_at", active.data["active_job"])
        repeated = self.client.post("/api/v1/ai-lab/ask/", self.payload, format="json")
        self.assertEqual(repeated.data["details"]["job_id"], response.data["job_id"])
        submit.assert_called_once()
        self.client.force_authenticate(self.learner)
        with override_settings(AI_LAB_USER_IDS={str(self.learner.pk)}):
            self.assertIsNone(self.client.get("/api/v1/ai-lab/active/").data["active_job"])

    @patch.object(views._executor, "submit")
    @patch.object(views, "close_old_connections")
    def test_verified_findings_are_visible_while_running_recoverable_and_not_duplicated(self, close_connections, submit):
        job_id = self.client.post("/api/v1/ai-lab/ask/", self.payload, format="json").data["job_id"]
        citation = {"source_id": "P1", "quote": QUOTE, "summary_fa": "توضیح فارسی مطابق متن منبع",
                    "target": {"screen": "uptodateArticle", "params": {"id": "10"}}}
        event = {"part_index": 0, "question_fa": "سؤال", "article_id": "10", "citations": [citation]}
        final = {"parts": [], "model": "luna"}

        def produce(question, model, sources, history, request, progress, publish, observe):
            base = {"part_index": 0, "question_fa": "سؤال"}
            progress("retrieving")
            observe({**base, "type": "titles", "query": "concept", "articles": [{"id": "10", "title": "First article"}]})
            titles_only = self.client.get(f"/api/v1/ai-lab/results/{job_id}/").data
            self.assertEqual(titles_only["workflow"][0]["titles"], [{"id": "10", "title": "First article"}])
            self.assertEqual(titles_only["findings"], [])
            self.assertNotIn("result", titles_only)
            observe({**base, "type": "article", "article_id": "10", "title": "First article"})
            progress("selecting_sections")
            observe({**base, "type": "sections", "article_id": "10", "paragraph_count": 13,
                     "sections": [{"id": "T1", "heading": "Treatment"}]})
            progress("verifying")
            publish(event)
            running = self.client.get(f"/api/v1/ai-lab/results/{job_id}/").data
            self.assertEqual(running["status"], "running")
            self.assertNotIn("result", running)
            self.assertEqual(running["findings"][0]["citation"]["quote"], QUOTE)
            self.assertGreaterEqual(running["first_result_ms"], 0)
            self.assertNotIn("user_id", running)
            revision = running["revision"]
            unchanged = self.client.get(f"/api/v1/ai-lab/results/{job_id}/?after_revision={revision}").data
            self.assertNotIn("findings", unchanged)
            self.assertNotIn("workflow", unchanged)
            restored = self.client.get("/api/v1/ai-lab/active/").data["active_job"]
            self.assertEqual(restored["findings"], running["findings"])
            self.assertEqual(restored["workflow"], running["workflow"])
            self.assertIn("selecting_sections", running["stages_seen"])
            publish(event)  # A reconnect/repeated callback cannot append the same result twice.
            progress("answering")
            publish({**event, "article_id": "20"})  # P1 in a different article is a distinct finding.
            resumed = self.client.get(f"/api/v1/ai-lab/results/{job_id}/?after_revision={revision}").data
            self.assertEqual([item["id"] for item in resumed["findings"]], ["0:10:P1", "0:20:P1"])
            self.assertEqual([item["sequence"] for item in resumed["findings"]], [1, 2])
            return final

        with patch.object(views, "answer", side_effect=produce):
            views._run(job_id, self.admin, {**self.payload, "history": []}, "ai-lab:slot:0")
        completed = self.client.get(f"/api/v1/ai-lab/results/{job_id}/").data
        self.assertEqual(completed["status"], "complete")
        self.assertEqual(completed["result"], final)
        self.assertEqual(len(completed["findings"]), 2)
        final_again = self.client.get(f"/api/v1/ai-lab/results/{job_id}/?after_revision={completed['revision']}").data
        self.assertIn("result", final_again)
        self.client.force_authenticate(self.learner)
        with override_settings(AI_LAB_USER_IDS={str(self.learner.pk)}):
            denied = self.client.get(f"/api/v1/ai-lab/results/{job_id}/")
        self.assertEqual(denied.status_code, 404)
        self.assertNotIn("findings", denied.data)
        self.assertNotIn("workflow", denied.data)

    @patch.object(views._executor, "submit")
    def test_removed_model_jobs_are_expired_and_cannot_block_a_luna_request(self, submit):
        for model in ("gemma", "deepseek"):
            cache = caches["throttle"]
            cache.clear()
            job_id = str(uuid4())
            cache.set(f"ai-lab:job:{job_id}", {"user_id": self.admin.pk, **self.payload, "model": model,
                "status": "running", "stage": "starting", "created_at": time.time(), "heartbeat_at": time.time()})
            cache.set(f"ai-lab:user:{self.admin.pk}", job_id)
            cache.set("ai-lab:slot:0", job_id)
            self.assertIsNone(self.client.get("/api/v1/ai-lab/active/").data["active_job"])
            self.assertEqual(cache.get(f"ai-lab:job:{job_id}")["error"]["code"], "EXPERIMENT_EXPIRED")
            with patch.object(views, "answer") as answer, patch.object(views, "close_old_connections"):
                views._run(job_id, self.admin, {**self.payload, "model": model, "history": []}, "ai-lab:slot:0")
                answer.assert_not_called()
            response = self.client.post("/api/v1/ai-lab/ask/", self.payload, format="json")
            self.assertEqual(response.status_code, 202)
            SearchRun.objects.filter(pk=response.data["job_id"]).update(status="failed")

    @patch.object(views._executor, "submit")
    @patch.object(views, "close_old_connections")
    def test_failure_or_expiration_preserves_findings_and_never_resurrects_job(self, close_connections, submit):
        for expired in (False, True):
            caches["throttle"].clear()
            job_id = self.client.post("/api/v1/ai-lab/ask/", self.payload, format="json").data["job_id"]
            event = {"part_index": 0, "question_fa": "سؤال", "article_id": "10", "citations": [{"source_id": "P1"}]}
            def produce(question, model, sources, history, request, progress, publish, observe):
                publish(event)
                if expired:
                    key = f"ai-lab:job:{job_id}"
                    record = caches["throttle"].get(key)
                    record["heartbeat_at"] = time.time() - 46
                    caches["throttle"].set(key, record)
                    publish(event)
                    self.fail("Expired publisher continued")
                raise provider.ProviderError("PROVIDER_UNAVAILABLE")
            with patch.object(views, "answer", side_effect=produce):
                views._run(job_id, self.admin, {**self.payload, "history": []}, "ai-lab:slot:0")
            record = self.client.get(f"/api/v1/ai-lab/results/{job_id}/").data
            self.assertEqual(record["status"], "failed")
            self.assertEqual(len(record["findings"]), 1)
            self.assertEqual(record["error"]["code"], "EXPERIMENT_EXPIRED" if expired else "PROVIDER_UNAVAILABLE")

    @patch.object(views._executor, "submit")
    @patch.object(views, "close_old_connections")
    def test_progressive_findings_are_bounded_without_losing_final_result(self, close_connections, submit):
        job_id = self.client.post("/api/v1/ai-lab/ask/", self.payload, format="json").data["job_id"]
        def produce(question, model, sources, history, request, progress, publish, observe):
            publish({"part_index": 0, "question_fa": "سؤال", "article_id": "10",
                     "citations": [{"source_id": f"P{n}"} for n in range(jobs.MAX_FINDINGS + 3)]})
            return {"kept": "final answer"}
        with patch.object(views, "answer", side_effect=produce):
            views._run(job_id, self.admin, {**self.payload, "history": []}, "ai-lab:slot:0")
        record = self.client.get(f"/api/v1/ai-lab/results/{job_id}/").data
        self.assertEqual(record["status"], "complete")
        self.assertTrue(record["findings_limited"])
        self.assertEqual(len(record["findings"]), jobs.MAX_FINDINGS)
        self.assertEqual(record["result"], {"kept": "final answer"})

    @patch.object(views._executor, "submit")
    def test_dead_worker_lock_is_released_and_old_job_cannot_reappear(self, submit):
        response = self.client.post("/api/v1/ai-lab/ask/", self.payload, format="json")
        old_id = response.data["job_id"]
        cache = caches["throttle"]
        key = f"ai-lab:job:{old_id}"
        record = cache.get(key)
        record["heartbeat_at"] = time.time() - 46
        cache.set(key, record)
        # A worker that died mid-run leaves a stale heartbeat behind; the
        # executor is mocked, so the run must be marked running explicitly.
        SearchRun.objects.filter(pk=old_id).update(status="running", started_at=timezone.now(),
                                                   heartbeat_at=timezone.now() - timedelta(seconds=46))
        response = self.client.post("/api/v1/ai-lab/ask/", self.payload, format="json")
        self.assertEqual(response.status_code, 202)
        self.assertNotEqual(response.data["job_id"], old_id)
        self.assertEqual(cache.get(key)["error"]["code"], "EXPERIMENT_EXPIRED")
        self.assertEqual(submit.call_count, 2)
        with patch.object(views, "close_old_connections"), patch.object(views, "answer") as answer:
            views._run(old_id, self.admin, {**self.payload, "history": []}, "ai-lab:slot:0")
            answer.assert_not_called()
        self.assertEqual(cache.get(f"ai-lab:user:{self.admin.pk}"), response.data["job_id"])

    @patch.object(views._executor, "submit")
    def test_missing_or_completed_job_cannot_leave_a_busy_lock(self, submit):
        cache = caches["throttle"]
        for record in [None, {"user_id": self.admin.pk, "status": "complete", "result": {}}]:
            cache.clear()
            job_id = str(uuid4())
            cache.set(f"ai-lab:user:{self.admin.pk}", job_id)
            cache.set("ai-lab:slot:0", job_id)
            if record:
                cache.set(f"ai-lab:job:{job_id}", record)
            response = self.client.post("/api/v1/ai-lab/ask/", self.payload, format="json")
            self.assertEqual(response.status_code, 202)
            SearchRun.objects.filter(pk=response.data["job_id"]).update(status="failed")

    @patch.object(views._executor, "submit")
    def test_live_hybrid_job_is_not_cut_off_by_total_age(self, submit):
        response = self.client.post("/api/v1/ai-lab/ask/", self.payload, format="json")
        job_id = response.data["job_id"]
        # The worker is mocked, so the run stays queued; this test is about
        # the total age cutoff, not admission.
        SearchRun.objects.filter(pk=job_id).update(status="running", started_at=timezone.now())
        key = f"ai-lab:job:{job_id}"
        cache = caches["throttle"]
        record = cache.get(key)
        record["created_at"] = time.time() - 601
        record["status"] = "running"
        cache.set(key, record)
        result = self.client.get(f"/api/v1/ai-lab/results/{job_id}/")
        self.assertEqual(result.data["status"], "running")


class ProviderSelectionTests(TestCase):
    databases = "__all__"

    def setUp(self):
        from .models import SearchProviderSetting
        SearchProviderSetting.objects.all().delete()
        self.addCleanup(SearchProviderSetting.objects.all().delete)

    def test_tars_switch_uses_tars_base_model_key_and_omits_unsupported_reasoning(self):
        key = "pk-" + "t" * 24
        provider_store.save(provider_store.PROVIDER_TARS, tars_api_key=key)
        from .models import SearchProviderSetting
        row = SearchProviderSetting.objects.get(pk=1)
        self.assertNotIn(key, row.encrypted_tars_api_key)
        self.assertEqual(provider_store.decrypt_tars_key(row.encrypted_tars_api_key), key)
        offer = {"model": "qwen3.8-flash", "choices": [{"message": {"content": '{"ok":true}'}, "finish_reason": "stop"}]}
        opener = MagicMock()
        opener.open.return_value.__enter__.return_value.read.return_value = json.dumps(offer).encode()
        with override_settings(AI_LAB_PROVIDER="gapgpt", AI_LAB_API_KEY="gapgpt-key", AI_LAB_MODEL="gpt-6-luna",
                               AI_LAB_BASE_URL="https://api.gapgpt.ir/v1", AI_LAB_REASONING_EFFORT="low",
                               AI_LAB_TARS_API_KEY="", AI_LAB_TARS_BASE_URL="https://api.tars.chat/v1",
                               AI_LAB_TARS_MODEL="qwen3.8-flash", AI_LAB_TARS_REASONING_EFFORT=""):
            self.assertEqual(provider.runtime()["provider"], "tars")
            self.assertEqual(provider.configured_models(), {"luna": "qwen3.8-flash"})
            self.assertEqual(provider.credentials(), {"luna": key})
            with patch.object(provider, "build_opener", return_value=opener):
                result, meta = provider.chat("luna", "Return JSON", {})
            request = opener.open.call_args.args[0]
            self.assertEqual(request.full_url, "https://api.tars.chat/v1/chat/completions")
            self.assertEqual(request.get_header("Authorization"), "Bearer " + key)
            sent = json.loads(request.data)
            self.assertEqual(sent["model"], "qwen3.8-flash")
            self.assertNotIn("reasoning_effort", sent)
            self.assertEqual(result, {"ok": True})
            self.assertEqual(meta["model"], "qwen3.8-flash")

    def test_tars_switch_routes_stream_to_tars_and_scrubs_its_key(self):
        key = "pk-" + "s" * 24
        provider_store.save(provider_store.PROVIDER_TARS, tars_api_key=key)
        lines = [
            "data: " + json.dumps({"model": "qwen3.8-flash", "choices": [
                {"index": 0, "delta": {"reasoning_content": "internal"}, "finish_reason": None}]}), "",
            "data: " + json.dumps({"model": "qwen3.8-flash", "choices": [
                {"index": 0, "delta": {"content": "پاسخ کامل"}, "finish_reason": None}]}), "",
            "data: " + json.dumps({"model": "qwen3.8-flash", "choices": [
                {"index": 0, "delta": {}, "finish_reason": "stop"}]}), "",
            "data: " + json.dumps({"choices": [], "usage": {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5}}), "",
            "data: [DONE]", "",
        ]
        client = MagicMock()
        response = client.return_value.__enter__.return_value.stream.return_value.__enter__.return_value
        response.status_code = 200
        response.iter_lines.return_value = iter(lines)
        output = []
        with override_settings(AI_LAB_PROVIDER="tars", AI_LAB_TARS_API_KEY=key,
                               AI_LAB_TARS_BASE_URL="https://api.tars.chat/v1",
                               AI_LAB_TARS_MODEL="qwen3.8-flash"), \
                patch.object(streaming.httpx, "Client", client):
            message, meta = streaming.stream_chat([{"role": "user", "content": "سؤال"}], on_delta=output.append)
        call = client.return_value.__enter__.return_value.stream.call_args
        self.assertEqual(call.args[1], "https://api.tars.chat/v1/chat/completions")
        self.assertEqual(call.kwargs["headers"]["Authorization"], "Bearer " + key)
        self.assertEqual(call.kwargs["json"]["model"], "qwen3.8-flash")
        self.assertNotIn("reasoning_effort", call.kwargs["json"])
        self.assertEqual("".join(output), "پاسخ کامل")
        self.assertEqual(message["content"], "پاسخ کامل")
        self.assertEqual(meta["reported_model"], "qwen3.8-flash")

    def test_switching_back_to_gapgpt_restores_gapgpt_settings(self):
        with override_settings(AI_LAB_PROVIDER="gapgpt", AI_LAB_API_KEY="gapgpt-key", AI_LAB_MODEL="gpt-6-luna",
                               AI_LAB_BASE_URL="https://api.gapgpt.ir/v1", AI_LAB_REASONING_EFFORT="low"):
            self.assertEqual(provider.runtime()["provider"], "gapgpt")
            self.assertEqual(provider.configured_models(), {"luna": "gpt-6-luna"})
            self.assertEqual(provider.credentials(), {"luna": "gapgpt-key"})
            provider_store.save(provider_store.PROVIDER_TARS, tars_api_key="pk-" + "x" * 24)
            self.assertEqual(provider.runtime()["provider"], "tars")
            provider_store.save(provider_store.PROVIDER_GAPGPT)
            self.assertEqual(provider.runtime()["provider"], "gapgpt")
            self.assertEqual(provider.configured_models(), {"luna": "gpt-6-luna"})
            self.assertEqual(provider.credentials(), {"luna": "gapgpt-key"})

    def test_tars_key_falls_back_to_environment_and_rejects_corrupt_encrypted_key(self):
        from .models import SearchProviderSetting
        SearchProviderSetting.objects.create(pk=1, provider="tars", encrypted_tars_api_key="not-a-token")
        with override_settings(AI_LAB_PROVIDER="tars", AI_LAB_TARS_API_KEY="pk-" + "e" * 24):
            self.assertEqual(provider.credentials(), {"luna": "pk-" + "e" * 24})
        with override_settings(AI_LAB_PROVIDER="tars", AI_LAB_TARS_API_KEY=""):
            self.assertEqual(provider_store.tars_config()["api_key"], "")
