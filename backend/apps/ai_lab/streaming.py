"""Stream Chat Completions text/tools without exposing provider bodies or reasoning."""
import json
import logging
import re
import time
from urllib.parse import urlsplit

import httpx
from django.conf import settings
from django.views.decorators.debug import sensitive_variables
from . import provider, telemetry
from . import transport_pool
from . import loadtest
from .provider import ProviderError


logger = logging.getLogger(__name__)

# Gateways spell the same terminal states differently; map them instead of
# calling a finished stream "incomplete" (or re-asking one that hit its cap).
FINISH_ALIASES = {"end_turn": "stop", "stop_sequence": "stop", "eos": "stop", "completed": "stop",
                  "function_call": "tool_calls", "tool_use": "tool_calls", "max_tokens": "length"}


def endpoint():
    base = provider.runtime()["base_url"].strip().rstrip("/")
    try:
        parsed = urlsplit(base)
        bad_port = parsed.port is not None and not 1 <= parsed.port <= 65535
    except ValueError:
        raise ProviderError("INVALID_PROVIDER_URL") from None
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
            or parsed.query or parsed.fragment or bad_port or re.search(r"\s", base)):
        raise ProviderError("INVALID_PROVIDER_URL")
    return base + "/chat/completions"


def sse_events(lines):
    """HTTPX incrementally decodes UTF-8; SSE data fields may span lines."""
    parts, size = [], 0
    for line in lines:
        size += len(line)
        if size > 2_000_000:
            raise ProviderError("RESPONSE_TOO_LARGE")
        if line == "":
            if parts:
                yield "\n".join(parts)
                parts = []
        elif line.startswith("data:"):
            parts.append(line[5:].lstrip(" "))
    if parts:
        yield "\n".join(parts)


def response_events(response):
    events = iter(sse_events(response.iter_lines()))
    for value in events:
        yield value
        if value == "[DONE]":
            # A logical SSE terminator is not the HTTP body's EOF. Drain the
            # bounded tail so httpcore can return the connection to its pool.
            with transport_pool.response_drain(response) as supported:
                if supported:
                    try:
                        for _ in events:
                            pass
                    except (httpx.HTTPError, OSError, TimeoutError):
                        pass  # The complete logical response was already read.
            return


def _unsafe(text, keys):
    """Never let any configured credential (active or fallback) reach a client."""
    if any(key and key in text for key in keys):
        return True
    return bool(re.search(r"sk-[A-Za-z0-9_-]{16,}", text))


@sensitive_variables()
def stream_chat(messages, *, tools=(), tool_choice="auto", max_tokens=2400,
                on_delta=lambda _: None, check_cancelled=lambda: None, response_format=None,
                reasoning_effort=None):
    if loadtest.active():
        return loadtest.stream_reply(messages, tools=tools, on_delta=on_delta,
                                     response_format=response_format)
    url = endpoint()
    active = provider.runtime()
    model = active["model"]
    if not re.fullmatch(r"[A-Za-z0-9_.:/-]{1,120}", model):
        raise ProviderError("INVALID_MODEL_CONFIGURATION")
    accepted = (model, *provider.response_model_aliases())
    secret = provider.credentials().get("luna")
    if not secret:
        raise ProviderError("KEY_NOT_CONFIGURED")
    try:
        scrub_keys = tuple({key for key in (secret, *provider.gapgpt_credentials().values()) if key})
    except Exception:
        scrub_keys = (secret,)
    effort = reasoning_effort
    if effort is None:
        effort = active.get("reasoning_effort")
    effort = provider.normalize_effort(effort)
    if effort not in {"", "none", "low", "medium", "high", "xhigh", "max"}:
        raise ProviderError("INVALID_REASONING_EFFORT")
    payload = {"model":model,"messages":messages,"stream":True,
               "stream_options":{"include_usage":True},"max_completion_tokens":max_tokens}
    pinned = provider.temperature()
    if pinned is not None:
        payload["temperature"] = pinned
    if effort:
        payload["reasoning_effort"] = effort
    if tools:
        payload.update(tools=list(tools),tool_choice=tool_choice,parallel_tool_calls=False)
    if response_format:
        payload["response_format"] = response_format
    content, calls, usage, finish, reported, completed, emitted = "", {}, {}, None, None, False, 0
    event_count = 0
    # Retain enough trailing characters to detect a credential spanning token
    # boundaries BEFORE any part of that credential reaches a client callback.
    lookbehind = max(128, len(secret) + 8)
    started = time.monotonic()
    try:
        with telemetry.model_attempt(max_completion_tokens=max_tokens):
            timeout = provider.reserve_request()
            check_cancelled()
            telemetry.provider_request_sent()
            with transport_pool.client(timeout) as client:
                with client.stream("POST",url,json=payload,headers={"Authorization":"Bearer "+secret}, timeout=timeout) as response:
                    if response.status_code != 200:
                        raise ProviderError("PROVIDER_HTTP_ERROR",response.status_code)
                    for raw in response_events(response):
                        check_cancelled(); provider.check_deadline()
                        event_count += 1
                        if raw == "[DONE]":
                            completed = True
                            continue
                        if _unsafe(raw, scrub_keys):
                            raise ProviderError("UNSAFE_PROVIDER_RESPONSE")
                        try:
                            value = json.loads(raw)
                        except ValueError:
                            raise ProviderError("INVALID_PROVIDER_RESPONSE") from None
                        if not isinstance(value,dict) or value.get("error"):
                            raise ProviderError("INVALID_PROVIDER_RESPONSE")
                        choices = value.get("choices",[])
                        if not isinstance(choices,list):
                            raise ProviderError("INVALID_PROVIDER_RESPONSE")
                        if "model" in value:
                            candidate = value["model"]
                            # Gateways can announce the stream or its usage with
                            # no generation choices and an empty model field.
                            # Such metadata must not erase a validated identity.
                            empty_metadata = not choices and (
                                candidate is None or isinstance(candidate,str) and not candidate.strip())
                            if not empty_metadata:
                                provider.validate_reported_model(candidate, accepted)
                                reported = candidate
                        if isinstance(value.get("usage"),dict):
                            usage = {k:v for k,v in value["usage"].items() if k in {"prompt_tokens","completion_tokens","total_tokens"} and type(v) is int and v>=0}
                            telemetry.provider_usage({"usage":value["usage"]})
                        for choice in choices:
                            if not isinstance(choice,dict) or choice.get("index",0) != 0:
                                raise ProviderError("INVALID_PROVIDER_RESPONSE")
                            finish = choice.get("finish_reason") or finish
                            if isinstance(finish, str):
                                finish = FINISH_ALIASES.get(finish.strip().lower(), finish)
                            delta = choice.get("delta") or {}
                            if not isinstance(delta,dict):
                                raise ProviderError("INVALID_PROVIDER_RESPONSE")
                            text = delta.get("content")
                            if text is not None:
                                if not isinstance(text,str):
                                    raise ProviderError("INVALID_PROVIDER_RESPONSE")
                                content += text
                                if len(content)>64000:
                                    raise ProviderError("RESPONSE_TOO_LARGE")
                                if _unsafe(content, scrub_keys):
                                    raise ProviderError("UNSAFE_PROVIDER_RESPONSE")
                                safe_end = max(emitted,len(content)-lookbehind)
                                if safe_end>emitted:
                                    on_delta(content[emitted:safe_end]); emitted=safe_end
                            deltas = delta.get("tool_calls",[])
                            if not isinstance(deltas,list):
                                raise ProviderError("INVALID_MODEL_OUTPUT")
                            for tool in deltas:
                                if not isinstance(tool,dict) or type(tool.get("index")) is not int or not 0<=tool["index"]<4:
                                    raise ProviderError("INVALID_MODEL_OUTPUT")
                                call = calls.setdefault(tool["index"],{"id":"","type":"function","function":{"name":"","arguments":""}})
                                if tool.get("id"):
                                    if not isinstance(tool["id"],str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,200}",tool["id"]):
                                        raise ProviderError("INVALID_MODEL_OUTPUT")
                                    call["id"] = tool["id"]
                                function = tool.get("function") or {}
                                if not isinstance(function,dict):
                                    raise ProviderError("INVALID_MODEL_OUTPUT")
                                for field in ["name","arguments"]:
                                    piece = function.get(field,"")
                                    if not isinstance(piece,str):
                                        raise ProviderError("INVALID_MODEL_OUTPUT")
                                    call["function"][field] += piece
                                    if len(call["function"][field])>8000:
                                        raise ProviderError("INVALID_MODEL_OUTPUT")
                if not completed or finish not in {"stop","tool_calls","length"}:
                    # Say WHICH way it ended so a cut-off stream (no terminator)
                    # is never confused with a finished one with an odd reason.
                    logger.warning(
                        "provider_stream_incomplete provider=%s model=%s done_seen=%s finish=%r events=%s "
                        "content_chars=%s tool_calls=%s elapsed_ms=%s", active.get("provider"), model,
                        completed, finish if isinstance(finish, str) else None, event_count, len(content),
                        len(calls), round((time.monotonic()-started)*1000))
                    raise ProviderError("PROVIDER_STREAM_INCOMPLETE")
                if finish == "length":
                    raise ProviderError("MODEL_OUTPUT_TRUNCATED")
                if finish == "tool_calls" and (not calls or any(not c["id"] for c in calls.values())):
                    raise ProviderError("INVALID_MODEL_OUTPUT")
                if calls and finish != "tool_calls":
                    raise ProviderError("INVALID_MODEL_OUTPUT")
                serialized_calls = json.dumps(calls,ensure_ascii=False)
                if _unsafe(serialized_calls, scrub_keys):
                    raise ProviderError("UNSAFE_PROVIDER_RESPONSE")
                if not calls and emitted<len(content):
                    on_delta(content[emitted:])
            meta = {"model":model,"reported_model":reported,"usage":usage,
                    "latency_ms":round((time.monotonic()-started)*1000)}
            telemetry.provider_usage(meta)
            message = {"role":"assistant","content":content or None}
            if calls:
                message["tool_calls"] = [calls[i] for i in sorted(calls)]
            return message, meta
    except (httpx.HTTPError,OSError,TimeoutError):
        raise ProviderError("PROVIDER_UNAVAILABLE") from None
    finally:
        telemetry.provider_transport_ms((time.monotonic()-started)*1000)
