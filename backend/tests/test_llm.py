"""LLM layer tests. Mock provider only: no SDK is imported and no network is used."""
import re
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest
from pydantic import BaseModel

from backend import config, llm


class Skills(BaseModel):
    skills: list[str]
    count: int


def test_mock_returns_validated_model():
    llm.set_mock_response(Skills, {"skills": ["Python", "SQL"], "count": 2})
    out = llm.generate_json("any prompt", Skills, fast=True)
    assert isinstance(out, Skills)
    assert out.skills == ["Python", "SQL"] and out.count == 2


def test_fast_flag_accepted_either_way():
    llm.set_mock_response(Skills, {"skills": [], "count": 0})
    assert llm.generate_json("p", Skills, fast=False) == llm.generate_json("p", Skills, fast=True)


def test_invalid_output_raises_without_leaking_values():
    secret = "SECRET-RESUME-TEXT"
    llm.set_mock_response(Skills, {"skills": secret, "count": secret})
    with pytest.raises(llm.LLMError) as exc:
        llm.generate_json("p", Skills)
    assert secret not in str(exc.value)
    assert "skills" in str(exc.value)


def test_prompt_text_never_appears_in_errors():
    prompt = "RESUME: Jane Doe, 12 Privet Drive"
    with pytest.raises(llm.LLMError) as exc:  # nothing registered for Skills
        llm.generate_json(prompt, Skills)
    assert "Jane" not in str(exc.value) and "Privet" not in str(exc.value)


def test_fenced_json_is_accepted():
    parsed = llm._parse('```json\n{"skills": ["Git"], "count": 1}\n```', Skills)
    assert parsed.skills == ["Git"]


def test_non_json_output_is_an_llm_error():
    with pytest.raises(llm.LLMError):
        llm._parse("not json at all", Skills)


def test_unknown_provider_is_an_error(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "nope")
    with pytest.raises(llm.LLMError, match="Unknown LLM_PROVIDER"):
        llm.generate_json("p", Skills)


class GoogleError(Exception):
    """Shaped like google-genai's APIError: code and message attributes, the whole response in str()."""

    def __init__(self, code: int, message: str):
        super().__init__(f"{code} INVALID_ARGUMENT. {{'error': {{'message': {message!r}}}}}")
        self.code, self.message = code, message


class AnthropicError(Exception):
    """Shaped like anthropic's APIStatusError: the clean text is api_message, not message."""

    def __init__(self, status_code: int, api_message: str):
        super().__init__(f"Error code: {status_code} - {{'error': {{'message': {api_message!r}}}}}")
        self.status_code, self.message, self.api_message = status_code, str(self), api_message


def test_provider_message_is_kept_out_of_the_log_safe_message(monkeypatch):
    monkeypatch.setattr(config, "GEMINI_API_KEY", "configured-key-0123")
    google_key = "AI" "za" + "0" * 35  # split so secret scans of this file stay quiet
    error = llm._failure("Gemini", GoogleError(400, f"Key configured-key-0123 or {google_key}\n is not valid."), "p")
    assert str(error) == "Gemini request failed (GoogleError, HTTP 400)"
    assert error.provider_message == "Key <key> or <key> is not valid."


def test_anthropic_api_message_is_preferred_and_long_messages_are_cut():
    error = llm._failure("Claude", AnthropicError(401, "invalid x-api-key"), "p")
    assert str(error) == "Claude request failed (AnthropicError, HTTP 401)"
    assert error.provider_message == "invalid x-api-key"
    long = llm._failure("Claude", AnthropicError(400, "word " * 200), "p").provider_message
    assert len(long) == llm.MAX_PROVIDER_MESSAGE and long.endswith("…")


def test_provider_message_quoting_the_prompt_is_withheld():
    prompt = "RESUME: Jane Doe, 12 Privet Drive, Little Whinging\nSkills: Python"
    quoted = GoogleError(400, "Cannot parse 'Jane Doe, 12 Privet Drive, Little Whinging Skills'")
    assert llm._failure("Gemini", quoted, prompt).provider_message is None
    assert llm._failure("Gemini", ConnectionError("offline"), prompt).provider_message is None  # no .message


def test_gemini_error_message_reaches_the_caller_without_the_key(monkeypatch):
    """GeminiProvider against a stand-in SDK (nothing imported, no network) that rejects the key."""
    key = "not-a-real-key-0123456789"

    class Models:
        def generate_content(self, **kwargs):
            raise GoogleError(400, f"API key not valid. Please pass a valid API key. ({key})")

    genai = ModuleType("google.genai")
    genai.Client = lambda api_key: SimpleNamespace(models=Models())
    genai.types = SimpleNamespace(GenerateContentConfig=lambda **kwargs: kwargs)
    google = ModuleType("google")
    google.genai = genai
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.genai", genai)
    monkeypatch.setattr(config, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(config, "GEMINI_API_KEY", key)

    with pytest.raises(llm.LLMError) as exc:
        llm.generate_json("TITLE: Data Analyst", Skills, fast=True)
    assert str(exc.value) == "Gemini request failed (GoogleError, HTTP 400)"
    assert exc.value.provider_message == "API key not valid. Please pass a valid API key. (<key>)"


def test_provider_names_registered():
    assert set(llm.PROVIDERS) == {"claude", "gemini", "mock"}


def test_only_llm_module_imports_an_sdk():
    backend = Path(__file__).resolve().parent.parent
    sdk = re.compile(r"^\s*(?:import|from)\s+(?:anthropic|google\.genai|google)\b", re.MULTILINE)
    offenders = [
        str(p.relative_to(backend))
        for p in backend.rglob("*.py")
        if p.name != "llm.py" and "tests" not in p.parts and sdk.search(p.read_text(encoding="utf-8"))
    ]
    assert offenders == []
