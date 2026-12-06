"""Fire N sign-up code requests in parallel and report the delivery window.

Local only, on purpose: it refuses to run unless SMS_BACKEND is "console", so
a mistaken invocation cannot spend real credit. It calls the service layer
directly, so the DRF throttles are not exercised -- the per-number and
per-address OTP limits are. Use it to answer "how long does the last of a
hundred people wait", not "do the HTTP limits hold" (apps.accounts.test_otp_queue
covers that).

With CELERY_TASK_ALWAYS_EAGER (the local default) each send runs in the
calling thread, so --concurrency is how many sends are in flight at once --
the same shape the production `otp` worker has.

    python manage.py otp_load_test --count 100 --concurrency 20 --latency-ms 300
"""

import statistics
import time
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import close_old_connections

from apps.accounts import otp, sms
from apps.accounts.models import OneTimeCode

FIRST_PHONE = "0999"


def phones(count):
    """Distinct numbers in a block no real subscriber holds."""
    return [f"{FIRST_PHONE}{index:07d}" for index in range(count)]


class Command(BaseCommand):
    help = "Send N sign-up codes in parallel on the console SMS backend and report timings."

    def add_arguments(self, parser):
        parser.add_argument("--count", type=int, default=100)
        parser.add_argument("--concurrency", type=int, default=20)
        parser.add_argument(
            "--latency-ms",
            type=int,
            default=300,
            help="Simulated provider latency per send (default 300ms).",
        )
        parser.add_argument(
            "--keep",
            action="store_true",
            help="Keep the codes this run created instead of deleting them.",
        )

    def handle(self, *args, **options):
        if settings.SMS_BACKEND != "console":
            raise CommandError(
                "Refusing to run: SMS_BACKEND must be 'console'. "
                "This command would otherwise spend real SMS credit."
            )

        count = options["count"]
        concurrency = max(1, options["concurrency"])
        latency = max(0, options["latency_ms"]) / 1000
        numbers = phones(count)
        real_send = sms.send_code
        started_outbox = len(sms.outbox)

        def slow_send(phone, code):
            time.sleep(latency)
            return real_send(phone, code)

        durations, errors = [], []

        def one(phone):
            close_old_connections()
            at = time.monotonic()
            try:
                otp.request_code(phone, OneTimeCode.SIGNUP)
                durations.append(time.monotonic() - at)
            except otp.OtpError as exc:
                errors.append(exc.code)
            finally:
                close_old_connections()

        self.stdout.write(
            f"count={count} concurrency={concurrency} latency={latency * 1000:.0f}ms "
            f"eager={settings.CELERY_TASK_ALWAYS_EAGER}"
        )
        if not settings.CELERY_TASK_ALWAYS_EAGER:
            self.stderr.write(
                "CELERY_TASK_ALWAYS_EAGER is off: this run measures enqueue only. "
                "Set it to True (the local default) to measure delivery."
            )

        started = time.monotonic()
        with mock.patch("apps.accounts.otp.send_code", side_effect=slow_send):
            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                list(pool.map(one, numbers))
        elapsed = time.monotonic() - started

        sent = len(sms.outbox) - started_outbox
        ordered = sorted(durations)
        self.stdout.write(f"sent={sent} errors={len(errors)} wall={elapsed:.2f}s")
        if ordered:
            self.stdout.write(
                "request latency "
                f"p50={statistics.median(ordered):.3f}s "
                f"p95={ordered[int(len(ordered) * 0.95) - 1]:.3f}s "
                f"max={ordered[-1]:.3f}s"
            )
        if errors:
            counts = {}
            for code in errors:
                counts[code] = counts.get(code, 0) + 1
            self.stdout.write(f"errors by code: {counts}")

        if not options["keep"]:
            removed = OneTimeCode.objects.filter(phone__in=numbers).delete()[0]
            self.stdout.write(f"cleaned up {removed} code rows")
