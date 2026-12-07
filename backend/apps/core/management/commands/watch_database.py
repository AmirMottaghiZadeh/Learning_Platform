"""Watch the database and alert over Telegram/Bale when it is down or restarts.

Designed for a scheduler that runs it every few minutes: each run is a single
check, the decision is written to a small state file, and repeated alerts are
suppressed by a cooldown.
"""

import json
import os
import time
from datetime import datetime
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import connections
from django.utils import timezone

from apps.core import ops_report
from apps.core.alerts import configured, send_alert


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
            finally:
                # Do not hold a Postgres connection through the sleep: this
                # process lives forever and would pin one client slot.
                connections.close_all()
            time.sleep(interval)

    def _check(self, options):
        state_file = Path(options["state_file"])
        state = self._read_state(state_file)
        now = timezone.now()

        report = ops_report.collect(state)
        database = report["database"]
        uptime = database.get("uptime_seconds")

        restarted = (
            database.get("raw") == "ok"
            and uptime is not None
            and uptime < options["min_uptime"]
            and self._restarted(uptime, state)
        )
        unhealthy = ops_report.problems(report)
        fingerprint = ",".join(unhealthy + (["restarted"] if restarted else []))

        message = ops_report.format_report(report, now)
        if restarted:
            message += f"\n🟠 دیتابیس ری‌استارت شد — عمر فعلی {int(uptime)} ثانیه"

        if fingerprint:
            last_at = self._parse_time(state.get("last_alert_at"))
            cooling = (
                state.get("last_fingerprint") == fingerprint
                and last_at is not None
                and (now - last_at).total_seconds() < options["cooldown"]
            )
            if cooling:
                self.stdout.write(f"skip: same problem already alerted at {last_at.isoformat()}")
            elif options["dry_run"]:
                self.stdout.write(f"would send ({report['status']}):\n{message}")
            else:
                delivered = send_alert(message)
                if delivered:
                    self.stdout.write(self.style.SUCCESS(f"sent ({report['status']}) via {', '.join(delivered)}"))
                    state["last_fingerprint"] = fingerprint
                    state["last_alert_at"] = now.isoformat()
                else:
                    self.stdout.write(self.style.WARNING("no channel accepted the alert"))
        else:
            state["last_fingerprint"] = None
            state["last_alert_at"] = None
            if options["notify_ok"]:
                self._send(message, "ok", options["dry_run"])

        if not options["dry_run"]:
            state.update(
                last_status=database.get("raw", "unknown"),
                last_uptime_seconds=uptime,
                db_size_bytes=database.get("size_bytes"),
                db_size_at=now.timestamp(),
                checkpoint=database.get("checkpoint_raw"),
                checked_at=now.isoformat(),
            )
            self._write_state(state_file, state)

        self.stdout.write(
            f"status={report['status']} db={database.get('raw')} uptime_s={uptime} "
            f"problems={fingerprint or '-'}"
        )

    @staticmethod
    def _restarted(uptime, state):
        previous = state.get("last_uptime_seconds")
        return not isinstance(previous, (int, float)) or uptime < previous

    def _send(self, message, label, dry_run):
        if dry_run:
            self.stdout.write(f"would send ({label}):\n{message}")
            return
        delivered = send_alert(message)
        if delivered:
            self.stdout.write(self.style.SUCCESS(f"sent ({label}) via {', '.join(delivered)}"))
        else:
            self.stdout.write(self.style.WARNING(f"no channel accepted the {label} message"))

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
