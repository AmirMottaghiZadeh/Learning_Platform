"""Server-only Chat Completions adapter. Never expose bodies or credentials."""
import json
from http.client import HTTPException
from contextlib import contextmanager
from contextvars import ContextVar
from pathlib import Path
import re
import time
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener as _urllib_opener, getproxies

from django.conf import settings
from django.views.decorators.debug import sensitive_variables

from . import telemetry
from . import http_transport
from . import loadtest

# Stable wire alias for existing clients/jobs, independent of the upstream model.
MODEL_ALIASES = ("luna",)
deadline = ContextVar("ai_lab_deadline", default=None)
_evaluation_budget = ContextVar("reference_evaluation_budget", default=None)
_request_budget = ContextVar("reference_request_budget", default=None)


class ProviderError(Exception):
    def __init__(self, code, status=0):
        self.code, self.status = code, status
        super().__init__(code)


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def build_opener(*handlers):
    # Preserve explicitly configured HTTPS/ALL proxy routing. The direct pool
    # never bypasses a proxy to send credentials along a different route.
    proxies = getproxies()
    pooled = settings.AI_LAB_HTTP_POOL_ENABLED and not (proxies.get("https") or proxies.get("all"))
    return http_transport.opener() if pooled else _urllib_opener(*handlers)


def check_deadline(*, minimum=0):
    remaining = None if deadline.get() is None else deadline.get() - time.monotonic()
    if remaining is not None and remaining <= minimum:
        raise ProviderError("EXPERIMENT_TIMEOUT")
    return remaining


def normalize_effort(value):
    """Accept the common environment spellings of "no reasoning".

    An env editor can leave a trailing dot/space or turn ``none`` into ``null``
    or ``off``. None of those should fail a search before any provider call.
    """
    effort = (value or "").strip().lower().strip(".,;")
    if effort in {"null", "off", "false"}:
        return ""
    return effort


def reserve_request():
    """Shared accounting for buffered and streamed paid requests; never replay."""
    timeout = settings.AI_LAB_TIMEOUT_SECONDS
    remaining = check_deadline(minimum=settings.AI_LAB_MIN_CALL_BUDGET_SECONDS)
    if remaining is not None:
        timeout = min(timeout, remaining)
    request_limit = _request_budget.get()
    if request_limit is not None and request_limit["used"] >= request_limit["limit"]:
        raise ProviderError("SEARCH_REQUEST_LIMIT")
    budget = _evaluation_budget.get()
    if budget is not None:
        remaining = budget["deadline"] - time.monotonic()
        if budget["used"] >= budget["max_requests"] or remaining <= 0:
            budget["exhausted"] = True
            raise ProviderError("EVALUATION_BUDGET_EXCEEDED")
        timeout = min(timeout, remaining)
        budget["used"] += 1
    if request_limit is not None:
        request_limit["used"] += 1
    return timeout


@contextmanager
def request_budget(*, limit=None):
    limit = settings.AI_LAB_MAX_PROVIDER_REQUESTS if limit is None else limit
    token = _request_budget.set({"used": 0, "limit": limit} if limit > 0 else None)
    try:
        yield
    finally:
        _request_budget.reset(token)


@contextmanager
def evaluation_budget(max_requests, max_seconds):
    """Bound paid requests in an explicit benchmark; never enabled by app traffic."""
    budget = {"max_requests": max_requests, "used": 0,
              "deadline": time.monotonic() + max_seconds, "exhausted": False}
    token = _evaluation_budget.set(budget)
    try:
        yield budget
    finally:
        _evaluation_budget.reset(token)


def runtime():
    """Active chat provider, read fresh so the manage dashboard switch is live."""
    from . import provider_store
    if provider_store.active_provider() == provider_store.PROVIDER_TARS:
        return provider_store.tars_config()
    effort = settings.AI_LAB_REASONING_EFFORT
    if effort is None:
        effort = settings.AI_LAB_LUNA_REASONING_EFFORT
    # Cache/release keys must not depend on credential-file availability.
    try:
        key = _gapgpt_api_key()
    except ProviderError:
        key = ""
    return {"provider": provider_store.PROVIDER_GAPGPT, "label": "GapGPT",
            "base_url": settings.AI_LAB_BASE_URL.strip().rstrip("/"),
            "model": settings.AI_LAB_MODEL,
            "api_key": key,
            "reasoning_effort": effort,
            "planner_reasoning_effort": getattr(settings, "AI_LAB_PLANNER_REASONING_EFFORT", ""),
            "key_source": "env" if key else ""}


def configured_models():
    return {alias: runtime()["model"] for alias in MODEL_ALIASES}


def response_model_aliases():
    """Only operator-approved IDs; never infer aliases from an upstream response."""
    aliases = settings.AI_LAB_RESPONSE_MODEL_ALIASES
    if (not isinstance(aliases, (list, tuple)) or len(aliases) > 16
            or any(not isinstance(alias, str) or not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,120}", alias)
                   for alias in aliases)):
        raise ProviderError("INVALID_RESPONSE_MODEL_CONFIGURATION")
    return tuple(sorted(set(aliases)))


def validate_reported_model(reported, accepted):
    if not isinstance(reported, str) or not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,120}", reported):
        raise ProviderError("INVALID_PROVIDER_RESPONSE")
    if not any(re.fullmatch(re.escape(model) + r"(?:-\d{4}-\d{2}-\d{2})?", reported, re.IGNORECASE)
               for model in accepted):
        raise ProviderError("MODEL_MISMATCH")


@sensitive_variables()
def _gapgpt_api_key():
    key = settings.AI_LAB_API_KEY or settings.AI_LAB_LUNA_API_KEY
    if settings.AI_LAB_CREDENTIALS_FILE and not key:
        path = Path(settings.AI_LAB_CREDENTIALS_FILE)
        try:
            if path.stat().st_mode & 0o077:
                raise ProviderError("CREDENTIAL_FILE_PERMISSIONS")
            text = path.read_text()
        except OSError:
            raise ProviderError("CREDENTIAL_FILE_UNAVAILABLE") from None
        label = ""
        file_keys = {}
        labelled_key = ""
        for line in text.splitlines():
            # The private file may use the same dotenv format as server settings.
            # Read only credential fields: model, URL and reasoning still come
            # exclusively from Django settings, with environment keys first.
            setting = re.fullmatch(r"\s*(?:export\s+)?([A-Z][A-Z0-9_]*)\s*=\s*(.*?)\s*", line)
            if setting:
                if setting[1] in {"AI_LAB_API_KEY", "AI_LAB_LUNA_API_KEY"}:
                    match = re.fullmatch(r"(['\"]?)(sk-[A-Za-z0-9_-]{16,})\1(?:\s+#.*)?", setting[2])
                    file_keys[setting[1]] = match[2] if match else ""
                continue
            match = re.search(r"sk-[A-Za-z0-9_-]{16,}", line)
            if match:
                alias = next((name for name in MODEL_ALIASES if name in label), None)
                if alias and not labelled_key:
                    labelled_key = match.group()
            elif line.strip():
                label = line.lower()
        key = (key or file_keys.get("AI_LAB_API_KEY")
               or file_keys.get("AI_LAB_LUNA_API_KEY") or labelled_key)
    return key


@sensitive_variables()
def credentials():
    from . import provider_store
    if provider_store.active_provider() == provider_store.PROVIDER_TARS:
        return {"luna": provider_store.tars_config()["api_key"]}
    return {"luna": _gapgpt_api_key()}


@sensitive_variables()
def gapgpt_credentials():
    """The original Google/GapGPT credential, independent of the active switch.

    Embeddings and benchmark secret scrubbing must not accidentally use the
    Tars key just because the chat provider was switched.
    """
    return {"luna": _gapgpt_api_key()}


@sensitive_variables()
def call(alias, payload):
    if alias not in MODEL_ALIASES:
        raise ProviderError("MODEL_NOT_SUPPORTED")
    profile = runtime()
    model = profile["model"]
    if not isinstance(model, str) or not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,120}", model):
        raise ProviderError("INVALID_MODEL_CONFIGURATION")
    accepted = (model, *response_model_aliases())
    key = credentials().get(alias)
    if not key:
        raise ProviderError("KEY_NOT_CONFIGURED")
    base = profile["base_url"]
    try:
        parsed = urlsplit(base)
        invalid_port = parsed.port is not None and not 1 <= parsed.port <= 65535
    except ValueError:
        raise ProviderError("INVALID_PROVIDER_URL") from None
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.query or parsed.fragment or invalid_port or re.search(r"\s", base)):
        raise ProviderError("INVALID_PROVIDER_URL")
    payload = {**payload, "model": model}
    request = Request(base + "/chat/completions", data=json.dumps(payload, ensure_ascii=False).encode(),
                      headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"}, method="POST")
    started = time.monotonic()
    timeout = reserve_request()
    try:
        telemetry.provider_request_sent()
        with build_opener(NoRedirect).open(request, timeout=timeout) as response:
            raw = response.read(2_000_001)
        check_deadline()
        if len(raw) > 2_000_000:
            raise ProviderError("RESPONSE_TOO_LARGE")
        # An upstream echo cannot leak keys through answers, usage, or debug metadata.
        text = raw.decode()
        secrets = set(credentials().values())
        try:
            secrets.update(gapgpt_credentials().values())
        except ProviderError:
            pass
        if any(secret and secret in text for secret in secrets) or re.search(r"sk-[A-Za-z0-9_-]{16,}", text):
            raise ProviderError("UNSAFE_PROVIDER_RESPONSE")
        data = json.loads(text)
    except HTTPError as exc:
        # Deliberately do not read/log the provider error body or repr(request).
        raise ProviderError("PROVIDER_HTTP_ERROR", exc.code) from None
    except (URLError, TimeoutError, OSError, HTTPException):
        check_deadline()
        raise ProviderError("PROVIDER_UNAVAILABLE") from None
    except (ValueError, UnicodeError):
        raise ProviderError("INVALID_PROVIDER_RESPONSE") from None
    finally:
        telemetry.provider_transport_ms((time.monotonic() - started) * 1000)
    if not isinstance(data, dict):
        raise ProviderError("INVALID_PROVIDER_RESPONSE")
    usage = data.get("usage") or {}
    if not isinstance(usage, dict):
        usage = {}
    telemetry.provider_usage({"usage":usage})
    reported = data.get("model")
    if reported is not None:
        validate_reported_model(reported, accepted)
    meta = {"model": model, "latency_ms": round((time.monotonic() - started) * 1000),
            "reported_model": reported,
            "usage": {k: v for k, v in usage.items() if k in {"prompt_tokens", "completion_tokens", "total_tokens", "input_tokens", "output_tokens"} and isinstance(v, int)}}
    return data, meta


def parse_json(text):
    if not isinstance(text, str):
        raise ProviderError("INVALID_MODEL_OUTPUT")
    text = text.strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text)
    try:
        result = json.loads(text)
    except ValueError:
        raise ProviderError("INVALID_MODEL_OUTPUT") from None
    if isinstance(result, list) and len(result) == 1 and isinstance(result[0], dict):
        result = result[0]
    if not isinstance(result, dict):
        raise ProviderError("INVALID_MODEL_OUTPUT")
    return result


def temperature():
    """Pinned sampling temperature for reproducible planner/rerank/writer output.

    An empty AI_LAB_TEMPERATURE omits the parameter for providers that reject it.
    """
    raw = str(getattr(settings, "AI_LAB_TEMPERATURE", "") or "").strip()
    if not raw:
        return None
    try:
        value = float(raw)
    except ValueError:
        return None
    return value if 0.0 <= value <= 2.0 else None


def _chat_once(alias, system, payload, max_tokens):
    effort = normalize_effort(runtime().get("reasoning_effort"))
    if effort not in {"", "none", "low", "medium", "high", "xhigh", "max"}:
        raise ProviderError("INVALID_REASONING_EFFORT")
    request = {"messages": [
        {"role": "system", "content": system},
        {"role": "user", "content": json.dumps(payload, ensure_ascii=False)},
    ], "max_completion_tokens": max_tokens, "stream": False}
    # An explicitly empty setting omits the parameter for compatible models
    # that do not support reasoning_effort. "none" still sends the literal value.
    if effort:
        request["reasoning_effort"] = effort
    pinned = temperature()
    if pinned is not None:
        request["temperature"] = pinned
    data, meta = call(alias, request)
    telemetry.provider_usage(meta)
    try:
        choice = data["choices"][0]
        text = choice["message"]["content"]
    except (KeyError, IndexError, TypeError):
        raise ProviderError("INVALID_PROVIDER_RESPONSE") from None
    if choice.get("finish_reason") == "length":
        error = ProviderError("MODEL_OUTPUT_TRUNCATED")
        error.metadata = meta
        raise error
    try:
        return parse_json(text), meta
    except ProviderError as exc:
        exc.metadata = meta
        raise


def chat(alias, system, payload, max_tokens=1000, *, retries=1):
    if loadtest.active():
        return loadtest.chat_reply(system, payload)
    if alias not in MODEL_ALIASES:
        raise ProviderError("MODEL_NOT_SUPPORTED")
    attempts = 1 + max(0, int(retries))
    for attempt in range(attempts):
        try:
            with telemetry.model_attempt(max_completion_tokens=max_tokens):
                return _chat_once(alias, system, payload, max_tokens)
        except ProviderError as exc:
            exc.model = configured_models()[alias]
            if exc.code not in {"INVALID_MODEL_OUTPUT", "MODEL_OUTPUT_TRUNCATED"} or attempt + 1 >= attempts:
                raise
            if exc.code == "MODEL_OUTPUT_TRUNCATED":
                max_tokens = min(8192, max(2048, max_tokens * 4))
            system += "\nYour previous output could not be parsed. Return ONLY one valid JSON object, no prose or markdown."
