"""Runtime chat-provider selection for smart search.

The manage dashboard stores which provider is active and, optionally, an
encrypted Tars API key. GapGPT keeps using the existing server settings and
credentials file. Everything here is read fresh on each request so a switch
in the dashboard takes effect for the next search without a restart.
"""
from base64 import urlsafe_b64encode
from hashlib import sha256

from cryptography.fernet import Fernet, InvalidToken
from django.conf import settings
from django.utils.crypto import salted_hmac
from django.views.decorators.debug import sensitive_variables

from .provider import ProviderError

PROVIDER_GAPGPT = "gapgpt"
PROVIDER_TARS = "tars"
TARS_DEFAULT_BASE_URL = "https://api.tars.chat/v1"
TARS_DEFAULT_MODEL = "qwen3.8-flash"


def _cipher():
    key = salted_hmac("ai-lab.provider.credentials.v1", "provider", secret=settings.SECRET_KEY,
                      algorithm="sha256").digest()
    return Fernet(urlsafe_b64encode(key))


@sensitive_variables()
def encrypt_tars_key(value):
    return _cipher().encrypt(value.encode()).decode() if value else ""


@sensitive_variables()
def decrypt_tars_key(value):
    if not value:
        return ""
    try:
        return _cipher().decrypt(value.encode()).decode()
    except (InvalidToken, ValueError):
        raise ProviderError("AI_LAB_TARS_KEY_UNAVAILABLE") from None


def _row():
    try:
        from .models import SearchProviderSetting
        return SearchProviderSetting.objects.filter(pk=1).first()
    except Exception:
        return None


def active_provider():
    default = str(getattr(settings, "AI_LAB_PROVIDER", PROVIDER_GAPGPT) or PROVIDER_GAPGPT).strip().lower()
    if default not in {PROVIDER_GAPGPT, PROVIDER_TARS}:
        default = PROVIDER_GAPGPT
    row = _row()
    if row and row.provider in {PROVIDER_GAPGPT, PROVIDER_TARS}:
        return row.provider
    return default


def normalize_tars_base_url(value):
    base = str(value or TARS_DEFAULT_BASE_URL).strip().rstrip("/")
    if base in {"https://api.tars.chat", "https://tars.chat"}:
        return base + "/v1"
    return base


def tars_config():
    row = _row()
    base = normalize_tars_base_url(getattr(settings, "AI_LAB_TARS_BASE_URL", TARS_DEFAULT_BASE_URL))
    model = str(getattr(settings, "AI_LAB_TARS_MODEL", TARS_DEFAULT_MODEL) or TARS_DEFAULT_MODEL).strip()
    env_key = str(getattr(settings, "AI_LAB_TARS_API_KEY", "") or "")
    db_key = ""
    if row and row.encrypted_tars_api_key:
        try:
            db_key = decrypt_tars_key(row.encrypted_tars_api_key)
        except ProviderError:
            db_key = ""
    return {
        "provider": PROVIDER_TARS,
        "label": "Tars",
        "base_url": base,
        "model": model,
        "api_key": env_key or db_key,
        "reasoning_effort": str(getattr(settings, "AI_LAB_TARS_REASONING_EFFORT", "") or "").strip().lower(),
        "planner_reasoning_effort": str(
            getattr(settings, "AI_LAB_TARS_PLANNER_REASONING_EFFORT", "") or "").strip().lower(),
        "key_source": "env" if env_key else "dashboard" if db_key else "",
    }


def state():
    """Safe display data for the manage page; never includes a key value."""
    row = _row()
    active = active_provider()
    config = tars_config()
    return {
        "provider": active,
        "stored_provider": row.provider if row else "",
        "tars_configured": bool(config["api_key"]),
        "tars_key_source": config["key_source"],
        "tars_key_saved": bool(row and row.encrypted_tars_api_key),
        "tars_base_url": config["base_url"],
        "tars_model": config["model"],
        "updated_at": row.updated_at if row else None,
    }


def save(provider, *, tars_api_key="", clear_tars_api_key=False, user=None):
    from django.db import transaction
    from .models import SearchProviderSetting
    if provider not in {PROVIDER_GAPGPT, PROVIDER_TARS}:
        raise ProviderError("INVALID_PROVIDER")
    with transaction.atomic():
        row, _ = SearchProviderSetting.objects.select_for_update().get_or_create(pk=1)
        row.provider = provider
        if tars_api_key:
            row.encrypted_tars_api_key = encrypt_tars_key(tars_api_key)
        elif clear_tars_api_key:
            row.encrypted_tars_api_key = ""
        row.updated_by = user if getattr(user, "pk", None) else None
        row.save()
    return row
