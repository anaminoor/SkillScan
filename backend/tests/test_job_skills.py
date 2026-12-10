"""Seed-time skill extraction: LLM path, retry, keyword fallback, and storage in the index."""
import json

import pytest

from backend import config, job_skills, llm, retriever
from backend.schemas import JobSkills
from backend.scripts import seed_jobs

POSTING = """We build things with Linux every day.

Responsibilities
- Maintain Docker images

Requirements
- Strong Python and SQL

Nice to have
- Redis, and some Kafka
"""


def pairs(items) -> list[tuple[str, str]]:
    return [(s.skill, s.importance) for s in items]


def test_llm_skills_are_normalized_and_deduplicated():
    llm.set_mock_response(JobSkills, {"skills": [
        {"skill": "pytorch", "importance": "Low"},
        {"skill": "torch", "importance": "high"},
        {"skill": "  Streamlit ", "importance": "medium"},
        {"skill": "a very long sentence about working well with other people", "importance": "high"},
    ]})
    result = job_skills.extract("ML Engineer", POSTING)
    assert result.method == "llm"
    assert pairs(result.skills) == [("PyTorch", "high"), ("Streamlit", "medium")]
    assert llm.mock_call_count(JobSkills) == 1


GOOD = {"skills": [{"skill": "Python", "importance": "high"}]}


def test_invalid_output_is_retried_once():
    llm.set_mock_response(JobSkills, [{"skills": [{"skill": "Python", "importance": "urgent"}]}, GOOD])
    assert job_skills.extract("Dev", POSTING).method == "llm"
    assert llm.mock_call_count(JobSkills) == 2


@pytest.mark.parametrize("answer", ["not json", "{}", {"skills": []}])
def test_unusable_output_falls_back_to_keywords(answer):
    llm.set_mock_response(JobSkills, answer)
    result = job_skills.extract("Dev", POSTING)
    assert result.method == "taxonomy" and not result.request_failed
    assert llm.mock_call_count(JobSkills) == 2
    assert ("Python", "high") in pairs(result.skills)


def test_request_failure_falls_back_without_retry():
    result = job_skills.extract("Dev", POSTING)  # nothing registered: the mock raises LLMError
    assert result.method == "taxonomy" and result.request_failed
    assert result.fallback_reason == "No mock response registered for JobSkills"  # no provider message to add


def test_request_failure_reason_includes_the_providers_message(monkeypatch):
    def fail(prompt, schema, fast=False):
        raise llm.LLMError("Gemini request failed (ClientError, HTTP 400)", "API key not valid.")

    monkeypatch.setattr(llm, "generate_json", fail)
    result = job_skills.extract("Dev", POSTING)
    assert result.fallback_reason == "Gemini request failed (ClientError, HTTP 400): API key not valid."


def test_keyword_importance_follows_the_headings():
    found = dict(pairs(job_skills.from_keywords("Backend Developer (Python)", POSTING)))
    assert found == {"Python": "high", "SQL": "high", "Linux": "medium", "Docker": "medium",
                     "Redis": "low", "Kafka": "low"}
    inline = dict(pairs(job_skills.from_keywords("Dev", "Requirements\n- Git\n- Nice to have: Docker\n"
                                                        "- Python is a plus\n- Linux")))
    assert inline == {"Git": "high", "Docker": "low", "Python": "low", "Linux": "high"}


def test_a_skill_inside_a_longer_name_is_not_counted_twice():
    found = dict(pairs(job_skills.from_keywords("React Native Developer", "- GitHub Actions and AWS Lambda")))
    assert set(found) == {"React Native", "GitHub Actions", "AWS Lambda"}
    both = dict(pairs(job_skills.from_keywords("Dev", "- GitHub Actions, and code review on GitHub")))
    assert set(both) == {"GitHub Actions", "GitHub"}


def test_bundled_jobs_all_get_usable_keyword_skills():
    jobs, _ = seed_jobs.load_jobs(seed_jobs.DEFAULT_SOURCE)
    for job in jobs:
        found = job_skills.from_keywords(job.title, job.description)
        assert len(found) >= 3 and any(s.importance == "high" for s in found), job.title


def write_jobs(tmp_path, count: int):
    path = tmp_path / "jobs.json"
    path.write_text(json.dumps([
        {"job_id": str(i), "title": f"Role {i}", "company": "C", "description": POSTING} for i in range(count)
    ]), encoding="utf-8")
    return path


def test_seeding_stores_skills_with_each_job(tmp_path, capsys):
    llm.set_mock_response(JobSkills, GOOD)
    assert seed_jobs.main(["--source", str(write_jobs(tmp_path, 2))]) == 0
    stored = retriever.JobIndex().search("Python")
    assert [pairs(r.job.required_skills) for r in stored] == [[("Python", "high")]] * 2
    assert "2 jobs by the LLM (mock), 0 by keyword fallback" in capsys.readouterr().out


def test_seeding_gives_up_on_an_unreachable_llm(tmp_path, monkeypatch, capsys):
    calls = []

    def fail(prompt, schema, fast=False):
        calls.append(1)
        raise llm.LLMError("Gemini request failed (ClientError, HTTP 429)")

    monkeypatch.setattr(llm, "generate_json", fail)
    assert seed_jobs.main(["--source", str(write_jobs(tmp_path, 8))]) == 0
    assert len(calls) == seed_jobs.MAX_REQUEST_FAILURES
    assert all(r.job.required_skills for r in retriever.JobIndex().search("Python"))
    out = capsys.readouterr().out
    assert "0 jobs by the LLM" in out and "HTTP 429" in out and "Stopped calling" in out


def test_seeding_prints_the_providers_message_at_the_first_failure(tmp_path, monkeypatch, capsys):
    def fail(prompt, schema, fast=False):
        raise llm.LLMError("Gemini request failed (ClientError, HTTP 400)",
                           "API key not valid. Please pass a valid API key.")

    monkeypatch.setattr(llm, "generate_json", fail)
    assert seed_jobs.main(["--source", str(write_jobs(tmp_path, 4))]) == 0
    out = capsys.readouterr().out
    first = ("First LLM problem (job 1 of 4): Gemini request failed (ClientError, HTTP 400): "
             "API key not valid. Please pass a valid API key.")
    assert first in out and out.count("API key not valid") == 1
    assert out.index(first) < out.index("Required skills:")


def test_no_llm_flag_makes_no_calls(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(llm, "generate_json", lambda *a, **k: pytest.fail("the LLM was called"))
    assert seed_jobs.main(["--source", str(write_jobs(tmp_path, 2)), "--no-llm"]) == 0
    assert "2 by keyword fallback" in capsys.readouterr().out
    assert config.LLM_PROVIDER == "mock"
