"""Deterministic stand-ins for paid provider calls during load tests.

Enabled only when LOADTEST_FAKE_PROVIDER is on AND the request belongs to an
account whose username starts with LOADTEST_USER_PREFIX. Every other account
keeps the real provider, so a load test cannot change a real answer.

The fake covers exactly the calls on the production smart-search path and
returns the shapes those callers parse; an unknown prompt raises instead of
guessing, so a new call site fails loudly the first time it is exercised.
Embedding vectors are deterministic per text, unit length and in the
configured dimension, so the vector index is exercised with consistent data.

The context variable is set by ``services.answer`` from the job's owner and is
therefore inherited by every helper it calls, including the Celery worker
process that runs the search.
"""

from contextlib import contextmanager
from contextvars import ContextVar
import hashlib
import json
import math
import random
import time

from django.conf import settings

_active = ContextVar("loadtest_fake_provider", default=False)


def active():
    return _active.get()


def is_test_user(user):
    username = getattr(user, "get_username", lambda: "")()
    prefix = getattr(settings, "LOADTEST_USER_PREFIX", "loadtest_")
    return bool(prefix and username) and username.startswith(prefix)


@contextmanager
def fake_for(request):
    enabled = bool(getattr(settings, "LOADTEST_FAKE_PROVIDER", False)
                   and is_test_user(getattr(request, "user", None)))
    token = _active.set(enabled)
    try:
        yield enabled
    finally:
        _active.reset(token)


def _pause():
    milliseconds = getattr(settings, "LOADTEST_SIMULATED_LATENCY_MS", 0)
    if milliseconds > 0:
        time.sleep(milliseconds / 1000)


def _kind(system):
    from apps.ai_retrieval import media, reranker
    from . import hybrid_agent, resource_lookup, verify
    if system == verify.VERIFY_PROMPT:
        return "verify"
    if system == reranker.PROMPT:
        return "rerank"
    if system == hybrid_agent.AGENT_PROMPT:
        return "plan"
    if system == resource_lookup.PLAN:
        return "resource_plan"
    if system == resource_lookup.SELECT:
        return "resource_select"
    if system == media.TABLE_PROMPT:
        return "table"
    return "unknown"


def _payload(messages):
    try:
        value = json.loads(messages[1]["content"])
    except (KeyError, IndexError, TypeError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def _meta(started):
    return {"model": settings.AI_LAB_MODEL, "reported_model": None,
            "usage": {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0},
            "latency_ms": round((time.monotonic() - started) * 1000)}


def chat_reply(system, payload):
    """Return (data, meta) for a buffered ``provider.chat`` call."""
    from .provider import ProviderError
    started = time.monotonic()
    _pause()
    kind = _kind(system)
    if kind == "verify":
        claims = payload.get("claims") or []
        data = {"verdicts": [{"id": claim.get("id", index + 1), "verdict": "supported",
                              "reason": "load test"} for index, claim in enumerate(claims)]}
    elif kind == "rerank":
        candidates = payload.get("candidates") or []
        data = {"order": [row.get("id") for row in candidates
                          if isinstance(row, dict) and row.get("id")]}
    elif kind == "resource_plan":
        data = {"requests": [], "clinical_question": payload.get("question", "")}
    elif kind == "resource_select":
        data = {"matches": [[] for _ in payload.get("requests", [])]}
    elif kind == "table":
        data = {"answer": "این پاسخ آزمایشی برای سنجش بار سرور است [P1]."}
    else:
        raise ProviderError("LOADTEST_UNSUPPORTED_PROMPT")
    return data, _meta(started)


def stream_reply(messages, *, tools=(), on_delta=lambda _: None, response_format=None):
    """Return (message, meta) for a streamed ``stream_chat`` call."""
    from .provider import ProviderError
    started = time.monotonic()
    _pause()
    system = messages[0].get("content", "") if messages else ""
    payload = _payload(messages)
    kind = _kind(system)
    has_tool_result = any(isinstance(msg, dict) and msg.get("role") == "tool" for msg in messages)
    if kind == "plan" and tools and not has_tool_result:
        question = str(payload.get("question") or "").strip()
        query = question if 2 <= len(question) <= 240 else "load test question"
        arguments = {
            "query": query[:240], "lookup_kind": "topic", "audience": "general",
            "intent": "treatment",
            "question_profile": {"kind": "general", "objectives": ["treatment"],
                                 "focus": (query or "load test")[:200], "regimen_requested": False},
        }
        message = {"role": "assistant", "content": None, "tool_calls": [{
            "id": "call_loadtest", "type": "function",
            "function": {"name": "search_references", "arguments": json.dumps(arguments, ensure_ascii=False)},
        }]}
    elif kind == "plan":
        sources = []
        for msg in reversed(messages):
            if msg.get("role") == "tool":
                try:
                    sources = json.loads(msg.get("content") or "{}").get("sources") or []
                except (TypeError, ValueError):
                    sources = []
                break
        if not sources:
            sources = (payload.get("evidence") or {}).get("sources") or []
        identifiers = [row.get("id") for row in sources if isinstance(row, dict) and row.get("id")]
        text = "این پاسخ آزمایشی برای سنجش بار سرور است."
        if identifiers:
            text += f" بر پایهٔ منبع [{identifiers[0]}]."
        for offset in range(0, len(text), 40):
            on_delta(text[offset:offset + 40])
        message = {"role": "assistant", "content": text}
    elif kind == "answer":
        sources = (payload.get("evidence") or {}).get("sources") or []
        identifiers = [row.get("id") for row in sources if isinstance(row, dict) and row.get("id")]
        text = "این پاسخ آزمایشی برای سنجش بار سرور است."
        if identifiers:
            text += f" بر پایهٔ منبع [{identifiers[0]}]."
        for offset in range(0, len(text), 40):
            on_delta(text[offset:offset + 40])
        message = {"role": "assistant", "content": text}
    elif kind == "table":
        text = json.dumps({"answer": "این پاسخ آزمایشی برای سنجش بار سرور است [P1]."}, ensure_ascii=False)
        on_delta(text)
        message = {"role": "assistant", "content": text}
    else:
        raise ProviderError("LOADTEST_UNSUPPORTED_PROMPT")
    return message, _meta(started)


def vector(text):
    """A deterministic unit vector for ``text`` in the configured dimension."""
    dimensions = settings.AI_LAB_EMBEDDING_DIMENSIONS
    seed = int.from_bytes(hashlib.sha256(text.encode("utf-8")).digest()[:8], "big")
    generator = random.Random(seed)
    values = [generator.uniform(-1, 1) for _ in range(dimensions)]
    norm = math.sqrt(sum(value * value for value in values)) or 1.0
    return [value / norm for value in values]


def embed(texts):
    _pause()
    return ([vector(text) for text in texts],
            {"latency_ms": 0, "inputs": len(texts), "estimated_input_tokens": 0, "usage": {}})
