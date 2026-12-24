"""The Groq provider against a stand-in for its HTTP API: no key, no network."""
import json

import pytest
from pydantic import BaseModel, Field

from backend import analyzer, config, llm, rewriter
from backend.schemas import Advice, ResumeProfile

PROMPT = "RESUME: Jane Doe, 12 Privet Drive"
KEY = "gsk_" + "x" * 40  # shaped like a Groq key, made up


class Profile(BaseModel):
    name: str = ""
    skills: list[str] = Field(default_factory=list)


def ok(content: dict, prompt_tokens: int = 100, completion_tokens: int = 20, remaining: int = 7000) -> tuple:
    headers = {"x-ratelimit-limit-tokens": "8000", "x-ratelimit-remaining-tokens": str(remaining)}
    body = {"choices": [{"message": {"content": json.dumps(content)}, "finish_reason": "stop"}],
            "usage": {"prompt_tokens": prompt_tokens, "completion_tokens": completion_tokens}}
    return 200, headers, body


def refused(status: int, message: str = "Rate limit reached for model", retry_after: str | None = None) -> tuple:
    headers = {"x-ratelimit-limit-tokens": "8000", "x-ratelimit-remaining-tokens": "0"}
    if retry_after is not None:
        headers["retry-after"] = retry_after
    return status, headers, {"error": {"message": message, "type": "tokens"}}


class FakeGroq:
    """Answers each request with the next queued reply (the last one repeats), and keeps the requests."""

    def __init__(self):
        self.replies: list[tuple] = []
        self.payloads: list[dict] = []
        self.timeouts: list[float] = []

    def __call__(self, payload, timeout):
        self.payloads.append(payload)
        self.timeouts.append(timeout)
        return self.replies[min(len(self.payloads), len(self.replies)) - 1]


@pytest.fixture
def groq(monkeypatch) -> FakeGroq:
    fake = FakeGroq()
    monkeypatch.setattr(config, "LLM_PROVIDER", "groq")
    monkeypatch.setattr(config, "GROQ_API_KEY", KEY)
    monkeypatch.setattr(llm, "_groq_post", fake)
    return fake


@pytest.fixture
def heard() -> list[llm.Event]:
    events: list[llm.Event] = []
    with llm.listening(events.append):
        yield events


def test_a_request_asks_for_strict_structured_output(groq):
    groq.replies = [ok({"name": "", "skills": ["Python"]})]
    assert llm.generate_json(PROMPT, Profile, fast=True).skills == ["Python"]
    sent = groq.payloads[0]
    assert sent["model"] == "groq-model" and sent["reasoning_effort"] == "low" and sent["include_reasoning"] is False
    form = sent["response_format"]
    assert form["type"] == "json_schema" and form["json_schema"]["strict"] is True
    schema = form["json_schema"]["schema"]
    assert schema["required"] == ["name", "skills"] and schema["additionalProperties"] is False
    assert "default" not in json.dumps(schema)
    assert KEY not in json.dumps(sent)  # the key goes in a header, never the body

    groq.replies = [ok({"rewrites": [], "tips": []})]
    llm.generate_json(PROMPT, Advice)
    assert groq.payloads[1]["reasoning_effort"] == "medium"


def test_nested_objects_are_strict_too_and_a_property_named_title_is_kept():
    schema = llm._strict_schema(ResumeProfile)
    experience = schema["$defs"]["Experience"]
    assert experience["required"] == ["title", "company", "bullets", "skills"]
    assert experience["additionalProperties"] is False


def test_a_bad_reasoning_effort_is_an_error_before_any_request(groq, monkeypatch):
    monkeypatch.setattr(config, "GROQ_REASONING_EFFORT", "max")
    with pytest.raises(llm.LLMError, match="GROQ_REASONING_EFFORT"):
        llm.generate_json(PROMPT, Advice)
    assert groq.payloads == []


def test_no_key_is_an_error_and_sends_nothing(groq, monkeypatch):
    monkeypatch.setattr(config, "GROQ_API_KEY", "")
    with pytest.raises(llm.LLMError, match="GROQ_API_KEY"):
        llm.generate_json(PROMPT, Profile)
    assert groq.payloads == []


def test_a_rate_limit_waits_as_long_as_retry_after_says(groq, sleeps):
    groq.replies = [refused(429, retry_after="7"), ok({"name": "", "skills": []})]
    llm.generate_json(PROMPT, Profile)
    assert len(groq.payloads) == 2 and sleeps[0] >= 7


def test_in_a_web_scan_a_rate_limit_is_retried_once_then_given_up(groq, sleeps, heard):
    groq.replies = [refused(429, retry_after="3")]
    with llm.budget(60), pytest.raises(llm.LLMError) as exc:
        llm.generate_json(PROMPT, Profile)
    assert len(groq.payloads) == 2 and len(sleeps) == 1
    assert exc.value.rate_limited and exc.value.transient
    assert [e.message for e in heard] == ["Groq rate-limited, retrying (1/1)..."]


def test_outside_a_web_scan_a_rate_limit_is_retried_like_the_others(groq, sleeps):
    groq.replies = [refused(429, retry_after="1")]
    with pytest.raises(llm.LLMError) as exc:
        llm.generate_json(PROMPT, Profile)
    assert len(groq.payloads) == 1 + len(llm.RETRY_DELAYS) and exc.value.rate_limited


def test_a_daily_limit_is_not_waited_out(groq, sleeps):
    groq.replies = [refused(429, retry_after="3600")]
    with pytest.raises(llm.LLMError) as exc:
        llm.generate_json(PROMPT, Profile)
    assert len(groq.payloads) == 1 and sleeps == [] and exc.value.rate_limited


def test_a_bad_request_is_not_retried_and_its_error_quotes_no_key_and_no_prompt(groq, sleeps):
    groq.replies = [refused(400, message=f"Invalid API Key {KEY}")]
    with pytest.raises(llm.LLMError) as exc:
        llm.generate_json(PROMPT, Profile)
    assert len(groq.payloads) == 1 and not exc.value.transient and not exc.value.rate_limited
    assert "HTTP 400" in str(exc.value) and "Jane" not in str(exc.value)
    assert KEY not in (exc.value.provider_message or "") and "<key>" in exc.value.provider_message

    groq.replies = [refused(400, message=f"Bad input near: {PROMPT}")]
    with pytest.raises(llm.LLMError) as exc:
        llm.generate_json(PROMPT, Profile)
    assert exc.value.provider_message is None  # it quoted the prompt


def test_a_cut_off_reply_is_an_output_error_worth_a_retry(groq):
    status, headers, body = ok({"name": "", "skills": []})
    body["choices"][0]["message"]["content"] = '{"name": "", "ski'
    groq.replies = [(status, headers, body)]
    with pytest.raises(llm.LLMOutputError):
        llm.generate_json(PROMPT, Profile)


def test_requests_are_paced_by_the_tokens_groq_says_are_left(groq, sleeps, heard):
    groq.replies = [ok({"name": "", "skills": []}, remaining=0)]
    llm.generate_json(PROMPT, Profile)
    assert sleeps == []  # nothing was known before the first answer
    llm.generate_json(PROMPT, Profile)
    cost = llm.prompt_tokens(PROMPT, Profile) + llm.ANSWER_RESERVE
    assert sleeps and abs(sleeps[0] - cost * 60 / 8000) < 1  # 8000 tokens a minute refill steadily
    assert heard[0].kind == "pacing" and heard[0].message.startswith("Groq: waiting")


def test_a_wait_longer_than_the_scan_has_left_falls_back_at_once(groq, sleeps, heard):
    groq.replies = [ok({"name": "", "skills": []}, remaining=0)]
    llm.generate_json(PROMPT, Profile)
    with llm.budget(0.5), pytest.raises(llm.LLMError) as exc:
        llm.generate_json(PROMPT, Profile)
    assert exc.value.rate_limited and len(groq.payloads) == 1 and sleeps == []
    assert [e.kind for e in heard] == ["rate_limit"]


def test_a_request_larger_than_the_minute_allows_is_refused_before_sending(groq):
    with pytest.raises(llm.LLMError, match="too large"):
        llm.generate_json("word " * 40_000, Profile)
    assert groq.payloads == []


def test_requests_and_tokens_are_metered(groq):
    groq.replies = [ok({"name": "", "skills": []}, prompt_tokens=300, completion_tokens=50)]
    totals: dict = {}
    with llm.metering(totals):
        llm.generate_json(PROMPT, Profile)
        llm.generate_json(PROMPT, Profile)
    assert totals == {"requests": 2, "prompt_tokens": 600, "completion_tokens": 100}


def test_the_token_limit_comes_from_groq_once_it_says(groq):
    assert llm.token_limit() == 8000  # GROQ_TPM until an answer reports it
    status, headers, body = ok({"name": "", "skills": []})
    groq.replies = [(status, {**headers, "x-ratelimit-limit-tokens": "30000"}, body)]
    llm.generate_json(PROMPT, Profile)
    assert llm.token_limit() == 30000


def test_other_providers_have_no_token_limit_and_name_themselves(monkeypatch):
    assert llm.token_limit() is None and llm.provider_label() is None and llm.model_name() is None
    for name, label in (("groq", "Groq"), ("gemini", "Gemini"), ("claude", "Claude")):
        monkeypatch.setattr(config, "LLM_PROVIDER", name)
        assert llm.provider_label() == label and llm.model_name()
    monkeypatch.setattr(config, "LLM_PROVIDER", "groq")
    assert llm.model_id() == llm.model_id(fast=True) == "groq:groq-model"


@pytest.mark.parametrize("selected", ["mock", "groq"])
def test_only_the_selected_provider_is_ever_called(selected, groq, monkeypatch):
    def never(self, prompt, schema, fast):
        raise AssertionError(f"{type(self).__name__} was called")

    for cls in (llm.ClaudeProvider, llm.GeminiProvider, llm.GroqProvider, llm.MockProvider):
        if cls is not llm.PROVIDERS[selected]:
            monkeypatch.setattr(cls, "complete_json", never)
    monkeypatch.setattr(config, "LLM_PROVIDER", selected)
    groq.replies = [ok({"name": "", "skills": ["SQL"]})]
    llm.set_mock_response(Profile, {"name": "", "skills": ["SQL"]})
    assert llm.generate_json(PROMPT, Profile).skills == ["SQL"]


# ---------------------------------------------------------------- the bullet batch under the limit

def jobs(n: int) -> list[rewriter.JobContext]:
    return [rewriter.JobContext(job_id=f"j{i}", title=f"Job {i}", skills=["PyTorch"],
                                bullets=[f"Built image classifier number {i} using PyTorch for a course"],
                                missing=[f"Skill{i}"]) for i in range(n)]


def test_the_bullet_batch_is_split_to_fit_the_token_limit(monkeypatch):
    monkeypatch.setattr(llm, "token_limit", lambda: 3500)
    batch = jobs(10)
    numbered = [b for job in batch for b in job.bullets]
    ids = {b: i for i, b in enumerate(numbered, 1)}
    found = rewriter.groups(batch, numbered, ids, {})
    assert len(found) > 1 and [job for group in found for job in group] == batch  # rank order kept
    for group in found:
        assert len(group) == 1 or rewriter._cost(group, numbered, ids, {}) <= 3500 * rewriter.SHARE_OF_LIMIT

    monkeypatch.setattr(llm, "token_limit", lambda: None)
    assert rewriter.groups(batch, numbered, ids, {}) == [batch]


def test_each_group_is_asked_and_answered_on_its_own(monkeypatch):
    monkeypatch.setattr(llm, "token_limit", lambda: 3500)
    batch = jobs(6)
    llm.set_mock_response(Advice, {"rewrites": [], "tips": [{"skill": "Skill0", "suggestion": "Do a course."}]})
    _, tips = rewriter.advise(batch)
    calls = llm.mock_call_count(Advice)
    assert calls > 2  # more than one group, each asked twice (nothing was reworded)
    assert tips["Skill0"] == "Do a course."


def test_after_a_rate_limit_later_groups_are_not_asked(monkeypatch):
    monkeypatch.setattr(llm, "token_limit", lambda: 3500)
    asked = []

    def limited(prompt, schema, fast=False):
        asked.append(schema)
        raise llm.LLMError("Groq request failed (GroqHTTPError, HTTP 429)", rate_limited=True)

    monkeypatch.setattr(llm, "generate_json", limited)
    suggestions, _ = rewriter.advise(jobs(6))
    assert len(asked) == 1
    assert {b.reason for bullets in suggestions.values() for b in bullets} == {rewriter.RATE_LIMITED_REASON}


def test_notices_name_the_provider_in_use_and_say_when_it_was_its_rate_limit(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "groq")
    assert analyzer.skills_by_keyword(True).message == (
        "Groq hit its rate limit, so your skills were found by keyword matching. Try again in a minute.")
    assert analyzer.rewrites_unavailable(False).message.startswith("Groq could not reword your bullets")
    monkeypatch.setattr(config, "LLM_PROVIDER", "mock")
    assert analyzer.skills_by_keyword().message.startswith("The AI could not be used")


def test_under_groqs_limit_a_long_resume_is_cut_to_fit_one_request(groq):
    from backend import parser

    cut = parser.prompt_chars()
    assert 0 < cut < parser.MAX_PROMPT_CHARS
    groq.replies = [ok({"skills": ["Python"], "projects": [], "experience": []})]
    parser.extract_profile("Python " * 10_000)
    sent = groq.payloads[0]["messages"][1]["content"]
    assert len(sent) <= len(parser._PROMPT) + cut
