"""Watch the database and alert over Telegram/Bale when it is down or restarts.

Designed for a scheduler that runs it every few minutes: each run is a single
check, the decision is written to a small state file, and repeated alerts are
suppressed by a cooldown.
"""

import json
import os
import time
from datetime import datetime, timezone as dt_timezone
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.utils import timezone

from apps.core.alerts import configured, send_alert
from apps.core.health import check_database, database_uptime_seconds


class Command(BaseCommand):
    help = "Alert on database downtime or a fresh restart over Telegram and Bale."

    def add_arguments(self, parser):
        parser.add_argument(
            "--state-file",
            default=str(Path(settings.BASE_DIR) / ".db-watch-state.json"),
            help="Where the last check is remembered.",
        )
        parser.add_argument(
            "--min-uptime",
            type=int,
            default=getattr(settings, "DB_WATCH_MIN_UPTIME_SECONDS", 900),
            help="An uptime below this many seconds counts as a fresh restart.",
        )
        parser.add_argument(
            "--cooldown",
            type=int,
            default=getattr(settings, "DB_WATCH_COOLDOWN_SECONDS", 3600),
            help="Do not repeat the same alert within this many seconds.",
        )
        parser.add_argument("--dry-run", action="store_true", help="Print the decision without sending.")
        parser.add_argument(
            "--notify-ok",
            action="store_true",
            help="Also send a short status message when the database is healthy.",
        )
        parser.add_argument("--test", action="store_true", help="Send one test message and exit.")
        parser.add_argument(
            "--loop",
            type=int,
            default=0,
            metavar="SECONDS",
            help="Keep checking every N seconds instead of exiting (for a dedicated worker).",
        )

    def handle(self, *args, **options):
        if options["test"]:
            return self._send_test(options["dry_run"])
        if options["loop"]:
            return self._loop(options)
        return self._check(options)

    def _loop(self, options):
        interval = max(30, options["loop"])
        self.stdout.write(f"watching the database every {interval}s")
        while True:
            try:
                self._check(options)
            except Exception as exc:  # noqa: BLE001 - one bad check must not stop the watcher
                self.stderr.write(f"check failed: {exc}")
            time.sleep(interval)

    def _check(self, options):
        state_file = Path(options["state_file"])
        state = self._read_state(state_file)
        now = timezone.now()

        status, latency_ms = check_database()
        uptime = database_uptime_seconds() if status == "ok" else None

        kind, message = self._decide(status, latency_ms, uptime, state, options["min_uptime"], now)

        if kind:
            last_kind = state.get("last_alert_kind")
            last_at = self._parse_time(state.get("last_alert_at"))
            within_cooldown = (
                last_kind == kind
                and last_at is not None
                and (now - last_at).total_seconds() < options["cooldown"]
            )
            if within_cooldown:
                self.stdout.write(f"skip: {kind} already alerted at {last_at.isoformat()}")
            elif options["dry_run"]:
                self.stdout.write(f"would send ({kind}):\n{message}")
            else:
                delivered = send_alert(message)
                if delivered:
                    self.stdout.write(self.style.SUCCESS(f"sent ({kind}) via {', '.join(delivered)}"))
                    state["last_alert_kind"] = kind
                    state["last_alert_at"] = now.isoformat()
                else:
                    self.stdout.write(self.style.WARNING(f"no channel accepted the ({kind}) alert"))
        else:
            state["last_alert_kind"] = None
            state["last_alert_at"] = None
            if options["notify_ok"]:
                self._send_status(status, latency_ms, uptime, now, options["dry_run"])

        if not options["dry_run"]:
            state.update(
                last_status=status,
                last_uptime_seconds=uptime,
                checked_at=now.isoformat(),
            )
            self._write_state(state_file, state)

        self.stdout.write(f"status={status} latency_ms={latency_ms} uptime_s={uptime}")

    def _decide(self, status, latency_ms, uptime, state, min_uptime, now):
        """Return the alert kind and message, or (None, "")."""
        stamp = now.astimezone(dt_timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        if status != "ok":
            return (
                "down",
                f"🔴 دیتابیس فارمنتا در دسترس نیست\n"
                f"وضعیت: {status} (تأخیر {latency_ms} ms)\n"
                f"زمان: {stamp}",
            )
        if uptime is None or uptime >= min_uptime:
            return None, ""
        previous = state.get("last_uptime_seconds")
        # A rising uptime means the same instance; only a reset is a restart.
        if isinstance(previous, (int, float)) and uptime >= previous:
            return None, ""
        return (
            "restarted",
            f"🟠 دیتابیس فارمنتا ری‌استارت شد\n"
            f"عمر فعلی: {int(uptime)} ثانیه\n"
            f"زمان: {stamp}",
        )

    def _send_status(self, status, latency_ms, uptime, now, dry_run):
        """Heartbeat message: proves the scheduler and the channels both work."""
        stamp = now.astimezone(dt_timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        age = "نامشخص" if uptime is None else self._format_age(uptime)
        message = (
            f"✅ دیتابیس فارمنتا سالم است\n"
            f"عمر: {age} | تأخیر: {latency_ms} ms\n"
            f"زمان: {stamp}"
        )
        if dry_run:
            self.stdout.write(f"would send (status):\n{message}")
            return
        delivered = send_alert(message)
        if delivered:
            self.stdout.write(self.style.SUCCESS(f"sent (status) via {', '.join(delivered)}"))
        else:
            self.stdout.write(self.style.WARNING("no channel accepted the status message"))

    @staticmethod
    def _format_age(seconds):
        seconds = int(seconds)
        if seconds < 120:
            return f"{seconds} ثانیه"
        if seconds < 7200:
            return f"{seconds // 60} دقیقه"
        if seconds < 172800:
            return f"{seconds // 3600} ساعت"
        return f"{seconds // 86400} روز"

    def _send_test(self, dry_run):
        if not configured():
            raise CommandError(
                "No alert channel configured. Set ALERT_TELEGRAM_BOT_TOKEN + "
                "ALERT_TELEGRAM_CHAT_ID and/or ALERT_BALE_BOT_TOKEN + ALERT_BALE_CHAT_ID."
            )
        message = "✅ پیام آزمایشی فارمنتا: کانال هشدار وصل است."
        if dry_run:
            self.stdout.write(f"would send: {message}")
            return
        delivered = send_alert(message)
        if not delivered:
            raise CommandError("No alert channel accepted the test message.")
        self.stdout.write(self.style.SUCCESS(f"test sent via {', '.join(delivered)}"))

    def _read_state(self, path):
        try:
            with path.open(encoding="utf-8") as handle:
                data = json.load(handle)
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _write_state(self, path, state):
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(path.suffix + ".tmp")
            with temporary.open("w", encoding="utf-8") as handle:
                json.dump(state, handle, ensure_ascii=False, indent=2, sort_keys=True)
            os.replace(temporary, path)
        except OSError as exc:
            # A read-only app directory must not turn a sent alert into a crash;
            # the cost of losing the state is at most one repeated message.
            self.stderr.write(f"warning: could not save watch state: {exc}")

    @staticmethod
    def _parse_time(value):
        if not isinstance(value, str):
            return None
        try:
            parsed = datetime.fromisoformat(value)
        except ValueError:
            return None
        return parsed if timezone.is_aware(parsed) else timezone.make_aware(parsed)
