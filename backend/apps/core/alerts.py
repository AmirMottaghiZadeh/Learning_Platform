"""Operator alerts over Telegram and Bale.

Both providers speak the same Bot API, so one code path serves them; only the
host differs. Tokens and chat IDs come from settings and are never logged.
"""

import json
import logging
from urllib.request import Request, urlopen

from django.conf import settings


logger = logging.getLogger(__name__)

TIMEOUT_SECONDS = 8


def _channels():
    """Return the configured (name, url, chat_id) triples.

    A channel is used only when both its token and chat id are set, so a
    half-filled configuration stays silent instead of raising on every run.
    """
    channels = []

    telegram_token = getattr(settings, "ALERT_TELEGRAM_BOT_TOKEN", "")
    telegram_chat = getattr(settings, "ALERT_TELEGRAM_CHAT_ID", "")
    if telegram_token and telegram_chat:
        channels.append(
            ("telegram", f"https://api.telegram.org/bot{telegram_token}/sendMessage", telegram_chat)
        )

    bale_token = getattr(settings, "ALERT_BALE_BOT_TOKEN", "")
    bale_chat = getattr(settings, "ALERT_BALE_CHAT_ID", "")
    if bale_token and bale_chat:
        channels.append(
            ("bale", f"https://tapi.bale.ai/bot{bale_token}/sendMessage", bale_chat)
        )

    return channels


def configured():
    """True when at least one channel has both a token and a chat id."""
    return bool(_channels())


def bots():
    """Return ``(name, api_base, token, allowed_chat_id)`` for each configured bot.

    The chat id doubles as the allowlist: the command bot answers only the
    operator chat that already receives alerts.
    """
    bots = []

    telegram_token = getattr(settings, "ALERT_TELEGRAM_BOT_TOKEN", "")
    telegram_chat = getattr(settings, "ALERT_TELEGRAM_CHAT_ID", "")
    if telegram_token and telegram_chat:
        bots.append(("telegram", "https://api.telegram.org", telegram_token, str(telegram_chat)))

    bale_token = getattr(settings, "ALERT_BALE_BOT_TOKEN", "")
    bale_chat = getattr(settings, "ALERT_BALE_CHAT_ID", "")
    if bale_token and bale_chat:
        bots.append(("bale", "https://tapi.bale.ai", bale_token, str(bale_chat)))

    return bots


def api_call(api_base, token, method, payload=None, timeout=TIMEOUT_SECONDS):
    """POST a Bot API method and return the decoded JSON body."""
    url = f"{api_base}/bot{token}/{method}"
    data = json.dumps(payload or {}).encode("utf-8")
    request = Request(url, data=data, headers={"Content-Type": "application/json"})
    with urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def send_alert(text):
    """Send ``text`` to every configured channel.

    Returns the names of the channels that accepted the message. Failures are
    logged and skipped: an unreachable messenger must never break the caller.
    """
    delivered = []
    for name, url, chat_id in _channels():
        payload = json.dumps(
            {"chat_id": chat_id, "text": text, "disable_web_page_preview": True}
        ).encode("utf-8")
        request = Request(url, data=payload, headers={"Content-Type": "application/json"})
        try:
            with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
                if response.status == 200:
                    delivered.append(name)
                else:
                    logger.warning("alert channel %s returned HTTP %s", name, response.status)
        except Exception as exc:  # noqa: BLE001 - a messenger outage is not our outage
            logger.warning("alert channel %s failed: %s", name, exc)
    return delivered
