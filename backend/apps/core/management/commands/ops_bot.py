"""Answer operator commands in the Telegram and Bale chats.

Runs as its own service (``SERVICE_ROLE=ops-bot``) and long-polls both bots.
Only the chat that already receives alerts may talk to it; every other chat is
ignored. All commands are read-only.
"""

import json
import os
import time
from datetime import datetime, timezone as dt_timezone
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError

from apps.core.alerts import api_call, bots
from apps.core.health import check_database, database_uptime_seconds


HELP = (
    "دستورهای فارمنتا:\n"
    "/status — وضعیت دیتابیس، تأخیر و عمر سرویس\n"
    "/uptime — فقط عمر دیتابیس\n"
    "/version — نسخه، محیط و کامیت مستقر\n"
    "/help — همین راهنما"
)


class Command(BaseCommand):
    help = "Answer /status, /uptime, /version and /help in the operator chats."

    def add_arguments(self, parser):
        parser.add_argument(
            "--state-file",
            default=str(Path(settings.BASE_DIR) / ".ops-bot-state.json"),
            help="Where the last processed update id per bot is remembered.",
        )
        parser.add_argument(
            "--poll-timeout",
            type=int,
            default=25,
            help="Long-polling timeout in seconds passed to getUpdates.",
        )
        parser.add_argument("--dry-run", action="store_true", help="Print replies instead of sending them.")
        parser.add_argument("--once", action="store_true", help="Run a single poll round and exit.")

    def handle(self, *args, **options):
        channels = bots()
        if not channels:
            raise CommandError(
                "No bot configured. Set ALERT_TELEGRAM_BOT_TOKEN + ALERT_TELEGRAM_CHAT_ID "
                "and/or ALERT_BALE_BOT_TOKEN + ALERT_BALE_CHAT_ID."
            )

        state_file = Path(options["state_file"])
        offsets = self._read_state(state_file)
        self.stdout.write(f"ops bot listening for: {', '.join(name for name, *_ in channels)}")

        while True:
            for name, api_base, token, allowed_chat in channels:
                try:
                    updates = self._poll(api_base, token, offsets.get(name, 0), options["poll_timeout"])
                except Exception as exc:  # noqa: BLE001 - a network blip must not stop the bot
                    self.stderr.write(f"{name}: poll failed: {exc}")
                    continue
                for update in updates:
                    offsets[name] = update.get("update_id", offsets.get(name, 0)) + 1
                    self._handle(api_base, token, allowed_chat, update, options["dry_run"])
                if updates:
                    self._write_state(state_file, offsets)
            if options["once"]:
                return
            time.sleep(1)

    def _poll(self, api_base, token, offset, timeout):
        payload = {"offset": offset, "timeout": timeout, "allowed_updates": ["message"]}
        result = api_call(api_base, token, "getUpdates", payload, timeout=timeout + 10)
        return result.get("result") or []

    def _handle(self, api_base, token, allowed_chat, update, dry_run):
        message = update.get("message") or {}
        chat_id = str((message.get("chat") or {}).get("id", ""))
        text = (message.get("text") or "").strip()
        if not chat_id or not text:
            return
        if chat_id != allowed_chat:
            self.stderr.write(f"ignored message from unauthorized chat {chat_id}")
            return

        command = text.split()[0].split("@")[0].lower()
        reply = self._reply(command)
        if reply is None:
            return
        if dry_run:
            self.stdout.write(f"would reply to {chat_id}:\n{reply}")
            return
        try:
            api_call(api_base, token, "sendMessage",
                     {"chat_id": chat_id, "text": reply, "disable_web_page_preview": True})
        except Exception as exc:  # noqa: BLE001 - a failed reply is not worth a crash
            self.stderr.write(f"reply failed: {exc}")

    def _reply(self, command):
        if command in {"/start", "/help"}:
            return HELP
        if command == "/status":
            return self._status_text()
        if command == "/uptime":
            status, latency_ms = check_database()
            if status != "ok":
                return f"🔴 دیتابیس در دسترس نیست ({status})"
            return f"⏱ عمر دیتابیس: {self._format_age(database_uptime_seconds())}"
        if command == "/version":
            return (
                f"نسخه: {settings.APP_VERSION}\n"
                f"محیط: {settings.ENVIRONMENT}\n"
                f"کامیت: {settings.RELEASE_SHA}"
            )
        return f"دستور ناشناخته: {command}\n\n{HELP}"

    def _status_text(self):
        status, latency_ms = check_database()
        uptime = database_uptime_seconds() if status == "ok" else None
        stamp = datetime.now(dt_timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
        if status != "ok":
            return f"🔴 دیتابیس در دسترس نیست\nوضعیت: {status} | تأخیر: {latency_ms} ms\nزمان: {stamp}"
        return (
            f"📊 وضعیت فارمنتا\n"
            f"دیتابیس: {status} ({latency_ms} ms)\n"
            f"عمر دیتابیس: {self._format_age(uptime)}\n"
            f"نسخه: {settings.APP_VERSION} | محیط: {settings.ENVIRONMENT}\n"
            f"زمان: {stamp}"
        )

    @staticmethod
    def _format_age(seconds):
        if seconds is None:
            return "نامشخص"
        seconds = int(seconds)
        if seconds < 120:
            return f"{seconds} ثانیه"
        if seconds < 7200:
            return f"{seconds // 60} دقیقه"
        if seconds < 172800:
            return f"{seconds // 3600} ساعت"
        return f"{seconds // 86400} روز"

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
            self.stderr.write(f"warning: could not save bot state: {exc}")
