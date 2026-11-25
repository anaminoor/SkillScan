"""LLM access layer: the ONLY module that may import an LLM SDK.

parser.py and analyzer.py call generate_json() and never touch a provider SDK.
The provider is chosen by LLM_PROVIDER in .env: "claude", "gemini" or "mock".

Privacy: prompts contain resume text, so nothing here logs a prompt or a
response, and LLMError messages never include prompt or response text.
"""
import json
import logging
import re
from typing import Protocol, TypeVar

from pydantic import BaseModel, ValidationError

from backend import config

T = TypeVar("T", bound=BaseModel)

# Generous on purpose: "thinking" tokens count against this limit, and a truncated reply is invalid JSON.
MAX_TOKENS = 16_384


class LLMError(RuntimeError):
    """Raised for any LLM failure. The message is safe to log (no prompt/response text)."""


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


def _failure(provider: str, error: Exception) -> LLMError:
    """A log-safe LLMError: exception type and HTTP status only, never the SDK's message."""
    status = getattr(error, "status_code", None) or getattr(error, "code", None)
    detail = type(error).__name__ + (f", HTTP {status}" if isinstance(status, int) else "")
    return LLMError(f"{provider} request failed ({detail})")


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
            msg = client.messages.create(
                model=model,
                max_tokens=MAX_TOKENS,
                system=_system_prompt(schema),
                messages=[{"role": "user", "content": prompt}],
            )
            return "".join(b.text for b in msg.content if b.type == "text")
        except Exception as e:
            raise _failure("Claude", e) from None


class GeminiProvider:
    def complete_json(self, prompt: str, schema: type[BaseModel], fast: bool) -> str:
        # `fast` is ignored: GEMINI_MODEL is already a Flash model.
        if not config.GEMINI_API_KEY:
            raise LLMError("GEMINI_API_KEY is not set")
        try:
            from google import genai
            from google.genai import types

            _quiet_sdk_logs("google_genai")
            client = genai.Client(api_key=config.GEMINI_API_KEY)
            resp = client.models.generate_content(
                model=config.GEMINI_MODEL,
                contents=prompt,
                config=types.GenerateContentConfig(
                    response_mime_type="application/json",
                    response_schema=schema,
                    system_instruction=_system_prompt(schema),
                    max_output_tokens=MAX_TOKENS,
                ),
            )
            return resp.text or ""
        except Exception as e:
            raise _failure("Gemini", e) from None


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
    """
    raw = get_provider().complete_json(prompt, schema, fast)
    return _parse(raw, schema)
