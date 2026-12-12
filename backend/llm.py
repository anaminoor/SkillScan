"""LLM access layer: the ONLY module that may import an LLM SDK.

parser.py and analyzer.py call generate_json() and never touch a provider SDK.
The provider is chosen by LLM_PROVIDER in .env: "claude", "gemini" or "mock".

Fast requests (skill extraction) go to CLAUDE_MODEL_FAST or GEMINI_MODEL_FAST, the
others (bullet rewrites) to CLAUDE_MODEL or GEMINI_MODEL. Gemini's fast model thinks
as little as GEMINI_THINKING_FAST says.

Gemini requests that fail for a passing reason (overloaded, rate-limited, timed
out) are retried with exponential backoff, then tried once on a fallback model:
GEMINI_MODEL for fast requests, GEMINI_MODEL_FALLBACK (if set) for the others.
Failures that waiting cannot fix (a bad request, key or model name) are never retried.

A caller can be told about retries and the fallback as they happen (listening), and
can give its LLM calls a time budget (budget): once it is spent, calls fail at once
with a transient LLMError, so callers fall back on their no-LLM paths.

Privacy: prompts contain resume text, so nothing here logs a prompt or a
response, and LLMError messages never include prompt or response text.
"""
import email.utils
import json
import logging
import random
import re
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from backend import config

T = TypeVar("T", bound=BaseModel)

# Generous on purpose: "thinking" tokens count against this limit, and a truncated reply is invalid JSON.
MAX_TOKENS = 16_384

# A failure is transient if waiting may fix it. 400, 401, 403 and 404 (a bad request, key or
# model name) are not, and are never retried. 529 is Anthropic's "overloaded".
TRANSIENT_STATUSES = frozenset({408, 429, 500, 502, 503, 504, 529})
FALLBACK_STATUSES = frozenset({429, 503})  # rate-limited or overloaded: a lighter model may still answer
RETRY_DELAYS = (2.0, 4.0, 8.0, 16.0)  # seconds before each retry, before jitter
JITTER = 0.2  # each wait varies by up to 20% either way
MAX_RETRY_AFTER = 60.0  # a request to wait longer than this (a daily quota, say) is not waited out
REQUEST_TIMEOUT = 120  # seconds per Gemini request; the SDK's default is to wait forever

_sleep = time.sleep  # tests replace this


# ---------------------------------------------------------------- progress and time budget

@dataclass(frozen=True)
class Event:
    """Something a waiting user may want to know. The message is fixed text, a provider or model
    name and counts: never prompt or response text."""

    kind: str  # "retry", "fallback" or "out_of_time"
    message: str


_listener: ContextVar[Callable[[Event], None] | None] = ContextVar("llm_listener", default=None)
_budget_end: ContextVar[float | None] = ContextVar("llm_budget_end", default=None)  # time.monotonic()


@contextmanager
def listening(callback: Callable[[Event], None]) -> Iterator[None]:
    """Send this context's retry, fallback and out-of-time events to `callback`."""
    token = _listener.set(callback)
    try:
        yield
    finally:
        _listener.reset(token)


@contextmanager
def budget(seconds: float) -> Iterator[None]:
    """Give this context's LLM calls `seconds` in all. Past that no request starts, no retry
    waits, and a request in flight is cut off by its timeout."""
    token = _budget_end.set(time.monotonic() + seconds)
    try:
        yield
    finally:
        _budget_end.reset(token)


def time_left() -> float | None:
    """Seconds left in this context's budget, or None if it has none."""
    end = _budget_end.get()
    return None if end is None else end - time.monotonic()


def _report(kind: str, message: str) -> None:
    callback = _listener.get()
    if callback is not None:
        try:
            callback(Event(kind, message))
        except Exception:  # a broken listener must not break the request
            pass


def _out_of_time(provider: str) -> "LLMError":
    _report("out_of_time", f"{provider}: out of time, finishing without the AI")
    return LLMError(f"{provider} request skipped: out of time", transient=True)


class LLMError(RuntimeError):
    """Raised for any LLM failure. The message is safe to log (no prompt/response text).

    provider_message is the provider's own explanation, if it gave one (such as Google's "API key
    not valid"), with API keys removed; it is None if it quoted the prompt. It is kept out of the
    message: show it only where the prompt holds no resume text, such as when seeding jobs.

    transient is True if the request failed for a passing reason (overloaded, rate-limited, timed
    out) even after any retries, so the same request may work later.
    """

    def __init__(self, message: str, provider_message: str | None = None, transient: bool = False):
        super().__init__(message)
        self.provider_message = provider_message
        self.transient = transient


class LLMOutputError(LLMError):
    """The model answered, but not with valid JSON for the schema (worth one retry)."""


class Provider(Protocol):
    def complete_json(self, prompt: str, schema: type[BaseModel], fast: bool) -> str:
        """Return the model's raw JSON text for `prompt`, shaped like `schema`."""


def _system_prompt(schema: type[BaseModel]) -> str:
    return (
        "Respond with a single JSON object and nothing else (no prose, no code fences). "
        "It must conform to this JSON Schema:\n" + json.dumps(schema.model_json_schema())
    )


def _quiet_sdk_logs(name: str) -> None:
    """SDK debug logs include request bodies (resume text). Call after importing the SDK,
    because the import itself may raise the level (e.g. ANTHROPIC_LOG=debug)."""
    logging.getLogger(name).setLevel(logging.WARNING)


MAX_PROVIDER_MESSAGE = 300
_ECHO_SPAN = 30  # this many characters of the prompt in a row count as quoting it
_KEY_LIKE = re.compile(r"AIza[\w-]{20,}|sk-ant-[\w-]{10,}")


def _cut(text: str) -> str:
    return text if len(text) <= MAX_PROVIDER_MESSAGE else text[:MAX_PROVIDER_MESSAGE - 1] + "…"


def _provider_message(error: Exception, prompt: str) -> str | None:
    """The provider's own error text on one line, API keys removed; None if there is none or it quotes the prompt."""
    text = getattr(error, "api_message", None) or getattr(error, "message", None)  # anthropic, google-genai
    if not isinstance(text, str):
        return None
    for key in (config.GEMINI_API_KEY, config.ANTHROPIC_API_KEY):
        if key:
            text = text.replace(key, "<key>")
    text = _cut(_KEY_LIKE.sub("<key>", " ".join(text.split())))  # keys go before cutting, which could split one
    flat_prompt = " ".join(prompt.split())
    if any(text[i:i + _ECHO_SPAN] in flat_prompt for i in range(len(text) - _ECHO_SPAN + 1)):
        return None
    return text or None


def _status(error: Exception) -> int | None:
    status = getattr(error, "status_code", None) or getattr(error, "code", None)
    return status if isinstance(status, int) else None


def _is_transient(error: Exception) -> bool:
    """Overloaded, rate-limited or timed out. Timeouts are recognised by class name (httpx's, the
    SDKs' own, the built-in TimeoutError), so no HTTP library is imported here."""
    return _status(error) in TRANSIENT_STATUSES or any("Timeout" in cls.__name__ for cls in type(error).__mro__)


def _describe(error: Exception) -> str:
    """Exception type and HTTP status only: safe to log."""
    status = _status(error)
    return type(error).__name__ + (f", HTTP {status}" if status is not None else "")


_DURATION = re.compile(r"\s*(\d+(?:\.\d+)?)s\s*")  # a protobuf Duration in JSON, such as "17s" or "0.5s"


def _retry_after(error: Exception) -> float | None:
    """Seconds the provider asked us to wait: a Retry-After header (seconds or a date), or the
    RetryInfo detail Google puts in the error body. None if there is no usable hint."""
    headers = getattr(getattr(error, "response", None), "headers", None)
    try:
        for name, value in headers.items() if headers is not None else ():
            if name.lower() != "retry-after":
                continue
            try:
                return max(0.0, float(value))
            except ValueError:
                when = email.utils.parsedate_to_datetime(value)
                return max(0.0, (when - datetime.now(timezone.utc)).total_seconds())
    except (AttributeError, TypeError, ValueError):
        pass  # an unreadable header is no hint; Google's RetryInfo may still be there
    body = getattr(error, "details", None)
    body = body.get("error", body) if isinstance(body, dict) else None
    for item in body.get("details", []) if isinstance(body, dict) else []:
        if isinstance(item, dict) and str(item.get("@type", "")).endswith("google.rpc.RetryInfo"):
            match = _DURATION.fullmatch(str(item.get("retryDelay", "")))
            if match:
                return float(match.group(1))
    return None


def _delay(retry: int, hint: float | None) -> float:
    """Seconds before retry number `retry` (from 0): exponential backoff with jitter, or the
    provider's hint if that is longer."""
    backoff = RETRY_DELAYS[retry] * random.uniform(1 - JITTER, 1 + JITTER)
    return max(backoff, hint or 0.0)


def _failure(provider: str, error: Exception, prompt: str, retries: int = 0, note: str = "") -> LLMError:
    """A log-safe LLMError: exception type and HTTP status in the message, never the SDK's text,
    which goes separately into provider_message."""
    detail = _describe(error) + (f", after {retries} {'retry' if retries == 1 else 'retries'}" if retries else "")
    return LLMError(f"{provider} request failed ({detail}{note})", _provider_message(error, prompt),
                    transient=_is_transient(error))


def _why(error: Exception) -> str:
    status = _status(error)
    if status == 429:
        return "rate-limited"
    return "busy" if status in TRANSIENT_STATUSES - {408, 504} else "timed out"


def _with_retries(provider: str, call: Callable[[str], str], model: str, fallback: str, prompt: str) -> str:
    """call(model), retrying transient failures up to len(RETRY_DELAYS) times. If the model is still
    overloaded or rate-limited after that, call(fallback) once. Raises a log-safe LLMError.
    Within a budget, a retry that would wait past its end is not made."""
    retries = 0
    while True:
        try:
            return call(model)
        except Exception as e:  # everything at the SDK boundary becomes an LLMError
            error = e
        hint = _retry_after(error)
        if not _is_transient(error) or retries == len(RETRY_DELAYS) or (hint or 0.0) > MAX_RETRY_AFTER:
            break
        wait, left = _delay(retries, hint), time_left()
        if left is not None and wait >= left:
            _report("out_of_time", f"{provider} still {_why(error)}: out of time, finishing without the AI")
            raise _failure(provider, error, prompt, retries, note="; out of time")
        _report("retry", f"{provider} {_why(error)}, retrying ({retries + 1}/{len(RETRY_DELAYS)})...")
        _sleep(wait)
        retries += 1
    if not fallback or fallback == model or _status(error) not in FALLBACK_STATUSES:
        raise _failure(provider, error, prompt, retries)
    left = time_left()
    if left is not None and left <= 0:
        _report("out_of_time", f"{provider} still {_why(error)}: out of time, finishing without the AI")
        raise _failure(provider, error, prompt, retries, note="; out of time")
    _report("fallback", f"{provider} still {_why(error)}, using fallback model {fallback}...")
    try:
        return call(fallback)
    except Exception as e:
        failure = _failure(provider, error, prompt, retries, note=f"; fallback {fallback}: {_describe(e)}")
        said = _provider_message(e, prompt)
        if said and said != failure.provider_message:
            parts = [failure.provider_message, f"fallback: {said}"]
            failure.provider_message = _cut(" | ".join(part for part in parts if part))
        raise failure from None


class ClaudeProvider:
    def complete_json(self, prompt: str, schema: type[BaseModel], fast: bool) -> str:
        if not config.ANTHROPIC_API_KEY:
            raise LLMError("ANTHROPIC_API_KEY is not set")
        model = config.CLAUDE_MODEL_FAST if fast else config.CLAUDE_MODEL
        # Catch everything at the SDK boundary so callers can always fall back on LLMError.
        try:
            import anthropic

            _quiet_sdk_logs("anthropic")
            client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
            left = time_left()
            msg = client.messages.create(
                model=model,
                max_tokens=MAX_TOKENS,
                system=_system_prompt(schema),
                messages=[{"role": "user", "content": prompt}],
                **({} if left is None else {"timeout": max(1.0, left)}),
            )
            return "".join(b.text for b in msg.content if b.type == "text")
        except Exception as e:
            raise _failure("Claude", e, prompt) from None


# Gemini's thinking levels (the API's thinking_level). The docs list "low" for every Gemini 3
# model, so it is the level for GEMINI_MODEL when it stands in for the fast model.
THINKING_LEVELS = ("minimal", "low", "medium", "high", "xhigh")
FALLBACK_THINKING = "low"


def _gemini_route(fast: bool) -> tuple[str, str, dict[str, str]]:
    """(model, fallback model, thinking level by model) for a request. A model missing from the
    levels keeps its own default."""
    if not fast:
        return config.GEMINI_MODEL, config.GEMINI_MODEL_FALLBACK, {}
    level = config.GEMINI_THINKING_FAST
    if level and level not in THINKING_LEVELS:
        raise LLMError(f"GEMINI_THINKING_FAST must be empty or one of: {', '.join(THINKING_LEVELS)}")
    levels = {config.GEMINI_MODEL_FAST: level} if level else {}
    if config.GEMINI_MODEL != config.GEMINI_MODEL_FAST:
        levels[config.GEMINI_MODEL] = FALLBACK_THINKING
    return config.GEMINI_MODEL_FAST, config.GEMINI_MODEL, levels


class GeminiProvider:
    def complete_json(self, prompt: str, schema: type[BaseModel], fast: bool) -> str:
        if not config.GEMINI_API_KEY:
            raise LLMError("GEMINI_API_KEY is not set")
        model, fallback, levels = _gemini_route(fast)
        try:
            from google import genai
            from google.genai import types

            _quiet_sdk_logs("google_genai")
            client = genai.Client(
                api_key=config.GEMINI_API_KEY,
                http_options=types.HttpOptions(timeout=REQUEST_TIMEOUT * 1000),  # milliseconds
            )
            settings = dict(
                response_mime_type="application/json",
                response_schema=schema,
                system_instruction=_system_prompt(schema),
                max_output_tokens=MAX_TOKENS,
            )
        except Exception as e:
            raise _failure("Gemini", e, prompt) from None

        def call(model: str) -> str:
            left = time_left()
            if left is not None and left <= 0:
                raise TimeoutError("budget spent")  # transient: counts like a timed-out request
            # Within a budget, a request may not outlast it.
            limit = {} if left is None else {"http_options": types.HttpOptions(
                timeout=int(max(1.0, min(REQUEST_TIMEOUT, left)) * 1000))}
            level = levels.get(model)
            thinking = {"thinking_config": types.ThinkingConfig(thinking_level=level.upper())} if level else {}
            request = types.GenerateContentConfig(**settings, **limit, **thinking)
            return client.models.generate_content(model=model, contents=prompt, config=request).text or ""

        return _with_retries("Gemini", call, model, fallback, prompt)


# Canned responses for the mock provider, keyed by pydantic schema class name.
# A response is a dict (sent as JSON) or a raw string (to simulate invalid output).
# A list is a sequence: one item per call, the last one repeating.
_MOCK_RESPONSES: dict[str, list] = {}
_MOCK_CALLS: dict[str, int] = {}


def set_mock_response(schema: type[BaseModel], data: "dict | str | list") -> None:
    _MOCK_RESPONSES[schema.__name__] = list(data) if isinstance(data, list) else [data]
    _MOCK_CALLS[schema.__name__] = 0


def mock_call_count(schema: type[BaseModel]) -> int:
    return _MOCK_CALLS.get(schema.__name__, 0)


def clear_mock_responses() -> None:
    _MOCK_RESPONSES.clear()
    _MOCK_CALLS.clear()


class MockProvider:
    """Returns canned JSON and ignores the prompt entirely."""

    def complete_json(self, prompt: str, schema: type[BaseModel], fast: bool) -> str:
        name = schema.__name__
        if name not in _MOCK_RESPONSES:
            raise LLMError(f"No mock response registered for {name}")
        queue = _MOCK_RESPONSES[name]
        item = queue[min(_MOCK_CALLS.get(name, 0), len(queue) - 1)]
        _MOCK_CALLS[name] = _MOCK_CALLS.get(name, 0) + 1
        return item if isinstance(item, str) else json.dumps(item)


PROVIDERS: dict[str, type] = {"claude": ClaudeProvider, "gemini": GeminiProvider, "mock": MockProvider}


def model_names() -> dict[str, str]:
    """The provider's models by role ("main", "fast", "fallback"), for display. Names only."""
    name = config.LLM_PROVIDER
    if name == "claude":
        return {"main": config.CLAUDE_MODEL, "fast": config.CLAUDE_MODEL_FAST}
    if name == "gemini":
        roles = {"main": config.GEMINI_MODEL, "fast": config.GEMINI_MODEL_FAST, "fallback": config.GEMINI_MODEL_FALLBACK}
        return {role: model for role, model in roles.items() if model}
    return {}


def model_id(fast: bool = False) -> str:
    """The provider and main model generate_json would use, such as "gemini:gemini-3.8-flash",
    for keying stored results. A fallback model's answer counts as this model's."""
    name = config.LLM_PROVIDER
    if name == "claude":
        return f"claude:{config.CLAUDE_MODEL_FAST if fast else config.CLAUDE_MODEL}"
    if name == "gemini":
        return f"gemini:{config.GEMINI_MODEL_FAST if fast else config.GEMINI_MODEL}"
    return name


def get_provider() -> Provider:
    name = config.LLM_PROVIDER
    try:
        return PROVIDERS[name]()
    except KeyError:
        raise LLMError(f"Unknown LLM_PROVIDER {name!r}; use one of: {', '.join(PROVIDERS)}") from None


_FENCE = re.compile(r"^\s*```(?:json)?\s*(.*?)\s*```\s*$", re.DOTALL)


def _parse(raw: str, schema: type[T]) -> T:
    text = _FENCE.sub(r"\1", raw)
    try:
        return schema.model_validate_json(text)
    except ValidationError as e:
        # Report only field paths and error kinds: pydantic's default message echoes input values.
        problems = "; ".join(f"{'.'.join(map(str, err['loc'])) or '<root>'}: {err['type']}" for err in e.errors())
        raise LLMOutputError(f"Model output did not match {schema.__name__}: {problems}") from None


def generate_json(prompt: str, schema: type[T], fast: bool = False) -> T:
    """Ask the configured LLM for JSON and return it validated as `schema`.

    fast=True selects the cheap model tier (skill extraction); otherwise the analysis model.
    Within a spent budget it raises a transient LLMError without asking the provider.
    """
    left = time_left()
    if left is not None and left <= 0:
        raise _out_of_time(config.LLM_PROVIDER.capitalize())
    raw = get_provider().complete_json(prompt, schema, fast)
    return _parse(raw, schema)
