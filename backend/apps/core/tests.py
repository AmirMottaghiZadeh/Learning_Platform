import gzip
import tempfile
from io import StringIO
from pathlib import Path
from unittest.mock import patch

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.test import Client, TestCase



class HealthCheckTests(TestCase):
    def test_health_check_returns_release_metadata_and_database_status(self):
        response = Client().get("/api/v1/health/")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["status"], "ok")
        self.assertEqual(response.json()["checks"]["database"], "ok")
        self.assertIn("database_latency_ms", response.json()["checks"])
        self.assertIsInstance(response.json()["checks"]["database_uptime_seconds"], (int, float))
        self.assertGreater(response.json()["checks"]["database_uptime_seconds"], 0)
        self.assertIn("X-Request-ID", response)

    def test_liveness_check_does_not_require_database_probe(self):
        response = Client().get("/api/v1/live/", HTTP_X_REQUEST_ID="test-request-id")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["checks"]["database"], "not_checked")
        self.assertEqual(response["X-Request-ID"], "test-request-id")

    def test_production_settings_restrict_rendering_to_json(self):
        """A browser's Accept header must never be able to reach
        BrowsableAPIRenderer in production: that HTML page needs DRF's own
        static assets, which CompressedManifestStaticFilesStorage doesn't
        reliably have in its hashed manifest, and rendering it 500s with
        "Missing staticfiles manifest entry" -- a real production incident
        this guards against.

        This can't be exercised end-to-end from a test running under local
        settings: DRF resolves a view's `renderer_classes` from
        DEFAULT_RENDERER_CLASSES once, as a class attribute, when the view
        module is first imported -- so overriding the REST_FRAMEWORK setting
        afterwards (override_settings) has no effect on an already-loaded
        view. Asserting against production.py's own source is what's left
        that actually verifies the fix without loading two conflicting
        settings modules (with their own validators) into one process.
        """
        source = Path(settings.BASE_DIR, "config", "settings", "production.py").read_text()
        self.assertIn(
            'REST_FRAMEWORK["DEFAULT_RENDERER_CLASSES"] = ["rest_framework.renderers.JSONRenderer"]',
            source,
        )

    def test_backup_command_supports_dry_run(self):
        output = StringIO()

        with override_settings(
            DATABASES={
                "default": {
                    "ENGINE": "django.db.backends.postgresql",
                    "NAME": "pharmexa",
                    "USER": "postgres",
                    "PASSWORD": "postgres",
                    "HOST": "127.0.0.1",
                    "PORT": "5432",
                    "CONN_HEALTH_CHECKS": True,
                }
            },
            DATABASE_URL="postgresql://postgres:postgres@127.0.0.1:5432/pharmexa",
        ):
            call_command("backup_database", "--dry-run", stdout=output)

        self.assertIn(".dump", output.getvalue())


class OpenAPISchemaTests(TestCase):
    def test_versioned_schema_includes_platform_api_paths(self):
        response = Client().get("/api/v1/schema/?format=json")

        self.assertEqual(response.status_code, 200)
        paths = response.json()["paths"]
        expected_paths = {
            "/api/v1/health/",
            "/api/v1/live/",
            "/api/v1/ready/",
            "/api/v1/auth/login/",
            "/api/v1/auth/register/",
            "/api/v1/auth/me/",
        }

        self.assertTrue(expected_paths.issubset(paths.keys()))
        self.assertGreater(len(paths), len(expected_paths))


class ResponseCompressionTests(TestCase):
    """API responses are gzip-compressed for clients that accept it."""

    URL = "/api/v1/schema/"  # public and large enough to be worth compressing

    def test_compressed_when_the_client_accepts_gzip(self):
        plain = Client().get(self.URL)
        compressed = Client().get(self.URL, HTTP_ACCEPT_ENCODING="gzip, deflate, br")

        self.assertEqual(compressed.status_code, 200)
        self.assertEqual(compressed["Content-Encoding"], "gzip")
        self.assertIn("Accept-Encoding", compressed["Vary"])
        body = gzip.decompress(compressed.content)
        self.assertEqual(body, plain.content)
        self.assertLess(len(compressed.content), len(plain.content) / 3)

    def test_left_alone_when_the_client_does_not_accept_gzip(self):
        response = Client().get(self.URL)
        self.assertEqual(response.status_code, 200)
        self.assertFalse(response.has_header("Content-Encoding"))


class DatabaseWatchTests(TestCase):
    """`watch_database` turns the ops report into a messenger alert."""

    COMMAND = "apps.core.management.commands.watch_database"

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.state = Path(directory.name) / "state.json"

    def run_watch(self, *extra):
        output = StringIO()
        call_command("watch_database", "--state-file", str(self.state), *extra, stdout=output)
        return output.getvalue()

    @staticmethod
    def fake(status="ok", raw="ok", uptime=86400.0):
        return {
            "database": {"status": "ok" if status == "ok" else status, "raw": raw, "uptime_seconds": uptime},
            "cache": {"status": "ok"},
            "broker": {"status": "ok"},
            "queues": {"status": "ok", "depths": {}},
            "reference": {"status": "ok"},
            "app": {"status": "ok", "requests": 0},
            "backup": {"status": "ok"},
            "status": status,
        }

    @patch(f"{COMMAND}.send_alert", return_value=["telegram"])
    @patch(f"{COMMAND}.ops_report.format_report", return_value="REPORT")
    @patch(f"{COMMAND}.ops_report.collect")
    def test_alerts_when_the_database_is_down(self, collect, _format, send):
        collect.return_value = self.fake("bad", "unavailable", None)

        text = self.run_watch()

        self.assertIn("sent (bad)", text)
        self.assertEqual(send.call_args.args[0], "REPORT")

    @patch(f"{COMMAND}.send_alert", return_value=["telegram"])
    @patch(f"{COMMAND}.ops_report.format_report", return_value="REPORT")
    @patch(f"{COMMAND}.ops_report.collect")
    def test_stays_quiet_while_everything_is_healthy(self, collect, _format, send):
        collect.return_value = self.fake()

        text = self.run_watch()

        send.assert_not_called()
        self.assertIn("status=ok", text)

    @patch(f"{COMMAND}.send_alert", return_value=["telegram"])
    @patch(f"{COMMAND}.ops_report.format_report", return_value="REPORT")
    @patch(f"{COMMAND}.ops_report.collect")
    def test_notify_ok_sends_the_report_as_a_heartbeat(self, collect, _format, send):
        collect.return_value = self.fake()

        text = self.run_watch("--notify-ok")

        self.assertIn("sent (ok)", text)
        send.assert_called_once()

    @patch(f"{COMMAND}.send_alert", return_value=["telegram"])
    @patch(f"{COMMAND}.ops_report.format_report", return_value="REPORT")
    @patch(f"{COMMAND}.ops_report.collect")
    def test_a_fresh_database_is_reported_as_a_restart(self, collect, _format, send):
        collect.return_value = self.fake("ok", "ok", 30.0)

        text = self.run_watch()

        self.assertIn("sent (ok)", text)
        self.assertIn("ری‌استارت", send.call_args.args[0])

    @patch(f"{COMMAND}.send_alert", return_value=["telegram"])
    @patch(f"{COMMAND}.ops_report.format_report", return_value="REPORT")
    @patch(f"{COMMAND}.ops_report.collect")
    def test_the_same_problem_is_not_repeated_inside_the_cooldown(self, collect, _format, send):
        collect.return_value = self.fake("bad", "unavailable", None)

        self.run_watch()
        text = self.run_watch()

        self.assertEqual(send.call_count, 1)
        self.assertIn("skip: same problem", text)

    @override_settings(
        ALERT_TELEGRAM_BOT_TOKEN="",
        ALERT_TELEGRAM_CHAT_ID="",
        ALERT_BALE_BOT_TOKEN="",
        ALERT_BALE_CHAT_ID="",
    )
    def test_test_flag_requires_a_configured_channel(self):
        with self.assertRaises(CommandError):
            call_command("watch_database", "--test", stdout=StringIO())


class OpsBotTests(TestCase):
    """The command bot answers only the operator chat, and only read-only facts."""

    COMMAND = "apps.core.management.commands.ops_bot"

    def bot(self):
        from apps.core.management.commands.ops_bot import Command

        return Command()

    def test_help_lists_the_commands_and_unknown_ones_are_rejected(self):
        self.assertIn("/status", self.bot()._reply("/help"))
        self.assertIn("/uptime", self.bot()._reply("/start"))
        self.assertIn("ناشناخته", self.bot()._reply("/rm-rf"))

    @patch(f"{COMMAND}.ops_report.format_report", return_value="FULL REPORT")
    @patch(f"{COMMAND}.ops_report.collect", return_value={})
    def test_status_returns_the_full_report(self, _collect, _format):
        self.assertEqual(self.bot()._reply("/status"), "FULL REPORT")

    @patch(f"{COMMAND}.api_call")
    def test_ignores_a_chat_that_is_not_the_operator(self, api):
        self.bot()._handle(
            "https://api.example", "token", "111",
            {"update_id": 1, "message": {"chat": {"id": 222}, "text": "/status"}},
            False,
        )

        api.assert_not_called()

    @patch(f"{COMMAND}.api_call")
    def test_answers_the_operator_chat(self, api):
        self.bot()._handle(
            "https://api.example", "token", "111",
            {"update_id": 1, "message": {"chat": {"id": 111}, "text": "/version"}},
            False,
        )

        self.assertEqual(api.call_args.args[2], "sendMessage")
        self.assertIn("نسخه", api.call_args.args[3]["text"])
