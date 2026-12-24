"""LLM layer tests. Mock provider only: no SDK is imported and no network is used."""
import email.utils
import re
import sys
from datetime import datetime, timedelta, timezone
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
    """Shaped like google-genai's APIError: code, message and details (the parsed body), the whole
    body in str(), and the HTTP response with its headers."""

    def __init__(self, code: int, message: str = "", retry_delay: str | None = None, headers: dict | None = None):
        info = [{"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": retry_delay}] if retry_delay else []
        self.details = {"error": {"code": code, "message": message, "details": info}}
        super().__init__(f"{code} STATUS. {self.details}")
        self.code, self.message = code, message
        self.response = SimpleNamespace(headers=headers or {})


class ReadTimeout(Exception):
    """Named like httpx's timeout, which llm.py recognises without importing httpx."""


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


@pytest.mark.parametrize("error, transient", [
    (GoogleError(503), True), (GoogleError(429), True), (GoogleError(500), True), (ReadTimeout(), True),
    (TimeoutError(), True), (AnthropicError(529, "Overloaded"), True),
    (GoogleError(400), False), (GoogleError(404), False), (ConnectionError("offline"), False), (ValueError(), False),
])
def test_transient_failures_are_told_apart(error, transient):
    assert llm._failure("Gemini", error, "p").transient is transient


@pytest.fixture
def gemini(monkeypatch):
    """GeminiProvider against a stand-in SDK (nothing imported, no network). Queue each model's
    outcomes, a JSON reply or an exception, in `outcomes`; the models asked land in `models`."""
    state = SimpleNamespace(outcomes={}, models=[], http_options=None, configs=[])

    class Models:
        def generate_content(self, model, contents, config):
            state.models.append(model)
            state.configs.append(config)
            outcome = state.outcomes[model].pop(0)
            if isinstance(outcome, Exception):
                raise outcome
            return SimpleNamespace(text=outcome)

    def client(api_key, http_options=None):
        state.http_options = http_options
        return SimpleNamespace(models=Models())

    genai = ModuleType("google.genai")
    genai.Client = client
    genai.types = SimpleNamespace(GenerateContentConfig=lambda **kw: kw, HttpOptions=lambda **kw: kw,
                                  ThinkingConfig=lambda **kw: kw)
    google = ModuleType("google")
    google.genai = genai
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.genai", genai)
    monkeypatch.setattr(config, "LLM_PROVIDER", "gemini")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "not-a-real-key-0123456789")
    return state


OK = '{"skills": ["SQL"], "count": 1}'


def busy(code: int = 503, **kwargs) -> GoogleError:
    return GoogleError(code, "This model is currently experiencing high demand.", **kwargs)


def test_gemini_error_message_reaches_the_caller_without_the_key(gemini):
    key = config.GEMINI_API_KEY
    gemini.outcomes["gemini-main"] = [GoogleError(400, f"API key not valid. Please pass a valid API key. ({key})")]
    with pytest.raises(llm.LLMError) as exc:
        llm.generate_json("TITLE: Data Analyst", Skills)
    assert str(exc.value) == "Gemini request failed (GoogleError, HTTP 400)"
    assert exc.value.provider_message == "API key not valid. Please pass a valid API key. (<key>)"


def test_gemini_extracts_skills_with_the_fast_model_thinking_little(gemini):
    gemini.outcomes["gemini-fast"] = [OK]
    gemini.outcomes["gemini-main"] = [OK]
    llm.generate_json("p", Skills, fast=True)
    llm.generate_json("p", Skills)  # bullet rewrites: the main model, at its own thinking level
    assert gemini.models == ["gemini-fast", "gemini-main"]
    assert gemini.configs[0]["thinking_config"] == {"thinking_level": "MINIMAL"}
    assert "thinking_config" not in gemini.configs[1]


def test_a_busy_fast_model_falls_back_to_the_main_model_thinking_low(gemini, sleeps, heard, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_MODEL_FALLBACK", "gemini-lite")  # for rewrites only
    gemini.outcomes["gemini-fast"] = [busy(503) for _ in range(5)]
    gemini.outcomes["gemini-main"] = [OK]
    llm.generate_json("p", Skills, fast=True)
    assert gemini.models == ["gemini-fast"] * 5 + ["gemini-main"]
    assert gemini.configs[-1]["thinking_config"] == {"thinking_level": llm.FALLBACK_THINKING.upper()}
    assert heard[-1].message == "Gemini still busy, using fallback model gemini-main..."


def test_with_no_thinking_level_set_the_fast_model_keeps_its_default(gemini, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_THINKING_FAST", "")
    gemini.outcomes["gemini-fast"] = [OK]
    llm.generate_json("p", Skills, fast=True)
    assert "thinking_config" not in gemini.configs[0]


def test_a_fast_model_that_is_the_main_model_has_no_fallback_and_its_own_level(gemini, sleeps, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_MODEL_FAST", "gemini-main")
    monkeypatch.setattr(config, "GEMINI_THINKING_FAST", "low")
    gemini.outcomes["gemini-main"] = [busy(503) for _ in range(5)]
    with pytest.raises(llm.LLMError):
        llm.generate_json("p", Skills, fast=True)
    assert gemini.models == ["gemini-main"] * 5
    assert {c["thinking_config"]["thinking_level"] for c in gemini.configs} == {"LOW"}


def test_an_unknown_thinking_level_is_refused_before_any_request(gemini, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_THINKING_FAST", "lowest")
    with pytest.raises(llm.LLMError) as exc:
        llm.generate_json("p", Skills, fast=True)
    assert "GEMINI_THINKING_FAST" in str(exc.value) and not exc.value.transient
    assert gemini.models == []


def test_gemini_requests_have_a_timeout(gemini):
    gemini.outcomes["gemini-main"] = [OK]
    llm.generate_json("p", Skills)
    assert gemini.http_options == {"timeout": llm.REQUEST_TIMEOUT * 1000}  # milliseconds


def test_transient_errors_are_retried_with_backoff_and_jitter(gemini, sleeps):
    gemini.outcomes["gemini-main"] = [busy(503), busy(429), ReadTimeout("timed out"), OK]
    assert llm.generate_json("p", Skills).skills == ["SQL"]
    assert gemini.models == ["gemini-main"] * 4
    assert len(sleeps) == 3
    for wait, base in zip(sleeps, llm.RETRY_DELAYS):
        assert base * (1 - llm.JITTER) <= wait <= base * (1 + llm.JITTER)


def test_gives_up_after_four_retries(gemini, sleeps, monkeypatch):
    monkeypatch.setattr(llm.random, "uniform", lambda low, high: high)  # the most jitter allowed
    gemini.outcomes["gemini-main"] = [busy(503) for _ in range(5)]
    with pytest.raises(llm.LLMError) as exc:
        llm.generate_json("p", Skills)
    assert str(exc.value) == "Gemini request failed (GoogleError, HTTP 503, after 4 retries)"
    assert exc.value.transient
    assert exc.value.provider_message == "This model is currently experiencing high demand."
    assert sleeps == pytest.approx([2.4, 4.8, 9.6, 19.2])  # 2, 4, 8 and 16 seconds, plus 20% jitter
    assert gemini.models == ["gemini-main"] * 5


@pytest.mark.parametrize("error", [busy(429, retry_delay="7s"), busy(503, headers={"Retry-After": "7"})],
                         ids=["Google RetryInfo", "Retry-After header"])
def test_a_retry_hint_is_honoured(gemini, sleeps, error):
    gemini.outcomes["gemini-main"] = [error, OK]
    llm.generate_json("p", Skills)
    assert sleeps == [7.0]  # longer than the 2 s backoff


def test_a_retry_after_date_is_honoured(gemini, sleeps):
    when = email.utils.format_datetime(datetime.now(timezone.utc) + timedelta(seconds=30), usegmt=True)
    gemini.outcomes["gemini-main"] = [busy(503, headers={"retry-after": when}), OK]
    llm.generate_json("p", Skills)
    assert sleeps == [pytest.approx(30, abs=2)]


def test_a_hint_beyond_the_cap_goes_straight_to_the_fallback(gemini, sleeps, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_MODEL_FALLBACK", "gemini-lite")
    gemini.outcomes["gemini-main"] = [busy(429, retry_delay="3600s")]  # a daily quota: waiting will not help
    gemini.outcomes["gemini-lite"] = [OK]
    assert llm.generate_json("p", Skills).skills == ["SQL"]
    assert gemini.models == ["gemini-main", "gemini-lite"] and sleeps == []


@pytest.mark.parametrize("code", [400, 401, 403, 404])
def test_config_errors_are_not_retried_or_sent_to_the_fallback(gemini, sleeps, monkeypatch, code):
    monkeypatch.setattr(config, "GEMINI_MODEL_FALLBACK", "gemini-lite")
    gemini.outcomes["gemini-main"] = [GoogleError(code, "Bad request")]
    with pytest.raises(llm.LLMError) as exc:
        llm.generate_json("p", Skills)
    assert str(exc.value) == f"Gemini request failed (GoogleError, HTTP {code})"
    assert not exc.value.transient
    assert gemini.models == ["gemini-main"] and sleeps == []


def test_fallback_model_is_tried_once_after_the_retries(gemini, sleeps, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_MODEL_FALLBACK", "gemini-lite")
    gemini.outcomes["gemini-main"] = [busy(503) for _ in range(5)]
    gemini.outcomes["gemini-lite"] = [OK]
    assert llm.generate_json("p", Skills).skills == ["SQL"]
    assert gemini.models == ["gemini-main"] * 5 + ["gemini-lite"] and len(sleeps) == 4


def test_a_failing_fallback_is_reported_with_the_main_error(gemini, sleeps, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_MODEL_FALLBACK", "gemini-lite")
    gemini.outcomes["gemini-main"] = [busy(429) for _ in range(5)]
    gemini.outcomes["gemini-lite"] = [GoogleError(404, "models/gemini-lite is not found"), OK]
    with pytest.raises(llm.LLMError) as exc:
        llm.generate_json("p", Skills)
    assert str(exc.value) == ("Gemini request failed (GoogleError, HTTP 429, after 4 retries; "
                              "fallback gemini-lite: GoogleError, HTTP 404)")
    assert exc.value.provider_message == ("This model is currently experiencing high demand. | "
                                          "fallback: models/gemini-lite is not found")
    assert exc.value.transient  # the main model was only busy
    assert gemini.models.count("gemini-lite") == 1  # once, never retried


@pytest.mark.parametrize("error", [GoogleError(500, "Internal error"), ReadTimeout("timed out")])
def test_other_transient_errors_are_retried_but_not_sent_to_the_fallback(gemini, sleeps, monkeypatch, error):
    monkeypatch.setattr(config, "GEMINI_MODEL_FALLBACK", "gemini-lite")
    gemini.outcomes["gemini-main"] = [error] * 5
    with pytest.raises(llm.LLMError) as exc:
        llm.generate_json("p", Skills)
    assert exc.value.transient and "after 4 retries" in str(exc.value)
    assert gemini.models == ["gemini-main"] * 5


def test_model_id_names_the_provider_and_model(monkeypatch):
    assert llm.model_id(fast=True) == "mock"
    monkeypatch.setattr(config, "LLM_PROVIDER", "gemini")
    assert llm.model_id(fast=True) == "gemini:gemini-fast"
    assert llm.model_id() == "gemini:gemini-main"
    monkeypatch.setattr(config, "LLM_PROVIDER", "claude")
    monkeypatch.setattr(config, "CLAUDE_MODEL_FAST", "claude-fast")
    assert llm.model_id(fast=True) == "claude:claude-fast"


def test_provider_names_registered():
    assert set(llm.PROVIDERS) == {"groq", "claude", "gemini", "mock"}


def test_only_llm_module_imports_an_sdk():
    backend = Path(__file__).resolve().parent.parent
    sdk = re.compile(r"^\s*(?:import|from)\s+(?:anthropic|google\.genai|google|groq)\b|api\.groq\.com", re.MULTILINE)
    offenders = [
        str(p.relative_to(backend))
        for p in backend.rglob("*.py")
        if p.name != "llm.py" and "tests" not in p.parts and sdk.search(p.read_text(encoding="utf-8"))
    ]
    assert offenders == []


# ---------------------------------------------------------------- progress events and the time budget

@pytest.fixture
def heard() -> list[llm.Event]:
    events: list[llm.Event] = []
    with llm.listening(events.append):
        yield events


def test_retries_and_the_fallback_are_reported(gemini, sleeps, heard, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_MODEL_FALLBACK", "gemini-lite")
    gemini.outcomes["gemini-main"] = [busy(503), busy(429), ReadTimeout(), busy(503), busy(503)]
    gemini.outcomes["gemini-lite"] = [OK]
    llm.generate_json("p", Skills)
    assert [(e.kind, e.message) for e in heard] == [
        ("retry", "Gemini busy, retrying (1/4)..."),
        ("retry", "Gemini rate-limited, retrying (2/4)..."),
        ("retry", "Gemini timed out, retrying (3/4)..."),
        ("retry", "Gemini busy, retrying (4/4)..."),
        ("fallback", "Gemini still busy, using fallback model gemini-lite..."),
    ]


def test_a_gateway_timeout_is_reported_as_a_timeout_not_as_busy(gemini, sleeps, heard):
    # Google answers 504 when a request runs past the timeout the SDK sent with it.
    gemini.outcomes["gemini-main"] = [busy(504), busy(408), OK]
    llm.generate_json("p", Skills)
    assert [e.message for e in heard] == ["Gemini timed out, retrying (1/4)...", "Gemini timed out, retrying (2/4)..."]


def test_a_broken_listener_does_not_break_the_request(gemini, sleeps):
    def broken(event):
        raise RuntimeError("listener failed")

    gemini.outcomes["gemini-main"] = [busy(503), OK]
    with llm.listening(broken):
        assert llm.generate_json("p", Skills).skills == ["SQL"]


def test_a_spent_budget_skips_the_request(heard):
    llm.set_mock_response(Skills, {"skills": ["SQL"], "count": 1})
    with llm.budget(0), pytest.raises(llm.LLMError) as exc:
        llm.generate_json("p", Skills)
    assert exc.value.transient and llm.mock_call_count(Skills) == 0
    assert [e.kind for e in heard] == ["out_of_time"]
    assert llm.time_left() is None  # the budget ends with its block


def test_no_retry_waits_past_the_budget(gemini, sleeps, heard, monkeypatch):
    monkeypatch.setattr(config, "GEMINI_MODEL_FALLBACK", "gemini-lite")
    gemini.outcomes["gemini-main"] = [busy(503), busy(503), OK]
    with llm.budget(3), pytest.raises(llm.LLMError, match="after 1 retry; out of time") as exc:
        llm.generate_json("p", Skills)  # the second wait, about 4 s, would not fit; nor does the fallback run
    assert len(sleeps) == 1 and gemini.models == ["gemini-main"] * 2 and exc.value.transient
    assert [e.kind for e in heard] == ["retry", "out_of_time"]


def test_within_a_budget_a_request_may_not_outlast_it(gemini):
    gemini.outcomes["gemini-main"] = [OK, OK]
    llm.generate_json("p", Skills)
    assert "http_options" not in gemini.configs[0]  # the client's REQUEST_TIMEOUT applies
    with llm.budget(30):
        llm.generate_json("p", Skills)
    assert 29_000 <= gemini.configs[1]["http_options"]["timeout"] <= 30_000  # milliseconds
