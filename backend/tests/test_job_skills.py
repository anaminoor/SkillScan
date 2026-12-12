"""Seed-time skill extraction: LLM path, retry, keyword fallback, storage in the index, and
skipping and resuming when the LLM is busy."""
import json
import re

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
    assert result.request_failed and not result.transient


def test_a_busy_llm_is_reported_as_transient(monkeypatch):
    stub_llm(monkeypatch, lambda title, call: BUSY)
    result = job_skills.extract("Dev", POSTING)
    assert result.method == "taxonomy" and result.request_failed and result.transient


def test_request_key_changes_with_the_posting_provider_and_model(monkeypatch):
    key = job_skills.request_key("Dev", POSTING)
    assert key == job_skills.request_key("Dev", POSTING)
    assert key != job_skills.request_key("Dev", POSTING + "- Go\n")
    monkeypatch.setattr(config, "LLM_PROVIDER", "gemini")
    gemini = job_skills.request_key("Dev", POSTING)
    monkeypatch.setattr(config, "GEMINI_MODEL", "gemini-other")  # rewrites bullets: not the key's model
    assert job_skills.request_key("Dev", POSTING) == gemini
    monkeypatch.setattr(config, "GEMINI_MODEL_FAST", "gemini-other-lite")  # extracts the skills
    assert len({key, gemini, job_skills.request_key("Dev", POSTING)}) == 3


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
        raise llm.LLMError("Gemini request failed (ClientError, HTTP 401)")  # not transient: a bad key

    monkeypatch.setattr(llm, "generate_json", fail)
    assert seed_jobs.main(["--source", str(write_jobs(tmp_path, 8))]) == 0
    assert len(calls) == seed_jobs.MAX_REQUEST_FAILURES
    assert all(r.job.required_skills for r in retriever.JobIndex().search("Python"))
    out = capsys.readouterr().out
    assert "0 jobs by the LLM" in out and "HTTP 401" in out and "Stopped calling" in out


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


BUSY = llm.LLMError("Gemini request failed (ServerError, HTTP 503, after 4 retries)",
                    "This model is currently experiencing high demand.", transient=True)
BAD_KEY = llm.LLMError("Gemini request failed (ClientError, HTTP 401)")


def stub_llm(monkeypatch, outcome=lambda title, call: None) -> list[str]:
    """Answer GOOD, unless outcome(job title, call number) returns an error to raise. Returns the titles asked."""
    asked: list[str] = []

    def answer(prompt, schema, fast=False):
        asked.append(re.search(r"TITLE: (.*)", prompt).group(1))
        error = outcome(asked[-1], len(asked))
        if error:
            raise error
        return JobSkills.model_validate(GOOD)

    monkeypatch.setattr(llm, "generate_json", answer)
    return asked


def by_llm() -> int:
    """Jobs in the index whose skills are the LLM's (GOOD), not the keyword fallback's."""
    return sum(pairs(r.job.required_skills) == [("Python", "high")] for r in retriever.JobIndex().search("Python", k=50))


def test_busy_jobs_are_skipped_without_stopping_the_run(tmp_path, monkeypatch, capsys):
    asked = stub_llm(monkeypatch, lambda title, call: BUSY if call % 2 else None)  # busy every other call
    assert seed_jobs.main(["--source", str(write_jobs(tmp_path, 8))]) == 0
    out = capsys.readouterr().out
    assert len(asked) == 8 and by_llm() == 4
    assert ("Skipped job 1 of 8 (Role 0) for now: Gemini request failed (ServerError, HTTP 503, after 4 retries): "
            "This model is currently experiencing high demand.") in out
    assert out.count("Skipped job") == 4 and "4 jobs were skipped because the LLM was busy" in out
    assert "Stopped calling" not in out


def test_only_failures_waiting_cannot_fix_count_towards_the_stop_rule(tmp_path, monkeypatch, capsys):
    pattern = [BAD_KEY, BUSY, BAD_KEY, BUSY, BAD_KEY]  # the old rule stopped after the third failure
    asked = stub_llm(monkeypatch, lambda title, call: pattern[call - 1] if call <= len(pattern) else None)
    assert seed_jobs.main(["--source", str(write_jobs(tmp_path, 8))]) == 0
    assert len(asked) == 5
    assert f"Stopped calling the LLM after {seed_jobs.MAX_REQUEST_FAILURES} failed requests in a row" in capsys.readouterr().out


def test_a_run_resumes_with_the_jobs_it_skipped(tmp_path, monkeypatch, capsys):
    source = str(write_jobs(tmp_path, 4))
    stub_llm(monkeypatch, lambda title, call: BUSY if title == "Role 2" else None)
    assert seed_jobs.main(["--source", source]) == 0
    assert by_llm() == 3 and "Run the same command again later" in capsys.readouterr().out

    asked = stub_llm(monkeypatch)
    assert seed_jobs.main(["--source", source]) == 0
    assert asked == ["Role 2"]  # finished jobs are not asked again
    assert by_llm() == 4 and retriever.JobIndex().count() == 4
    assert "1 jobs by the LLM (mock), 3 done in an earlier run, 0 by keyword fallback" in capsys.readouterr().out

    assert seed_jobs.main(["--source", source]) == 0
    assert asked == ["Role 2"]  # nothing left to ask
    assert seed_jobs.main(["--source", source, "--fresh"]) == 0
    assert asked == ["Role 2", "Role 0", "Role 1", "Role 2", "Role 3"]


def test_a_long_busy_spell_skips_the_rest_of_the_run(tmp_path, monkeypatch, capsys):
    source = str(write_jobs(tmp_path, 8))
    asked = stub_llm(monkeypatch, lambda title, call: BUSY)
    assert seed_jobs.main(["--source", source]) == 0
    out = capsys.readouterr().out
    assert len(asked) == seed_jobs.MAX_BUSY_JOBS
    assert "skipped the remaining 5 jobs too" in out and "8 jobs were skipped because the LLM was busy" in out
    assert retriever.JobIndex().count() == 8  # all indexed, with keyword skills for now

    asked = stub_llm(monkeypatch)
    assert seed_jobs.main(["--source", source]) == 0
    assert len(asked) == 8 and by_llm() == 8


def test_progress_lines_count_jobs_processed_not_jobs_with_skills(tmp_path, monkeypatch, capsys):
    stub_llm(monkeypatch)
    source = str(write_jobs(tmp_path, 30))
    assert seed_jobs.main(["--source", source]) == 0
    out = capsys.readouterr().out
    assert "  ...25 of 30 jobs processed so far" in out and "30 jobs by the LLM (mock)" in out
    assert out.index("processed so far") < out.index("Required skills:")
    assert seed_jobs.main(["--source", source]) == 0  # all done before: no calls, so no progress lines
    assert "processed so far" not in capsys.readouterr().out


def test_no_llm_flag_makes_no_calls(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(llm, "generate_json", lambda *a, **k: pytest.fail("the LLM was called"))
    assert seed_jobs.main(["--source", str(write_jobs(tmp_path, 2)), "--no-llm"]) == 0
    assert "2 by keyword fallback" in capsys.readouterr().out
    assert config.LLM_PROVIDER == "mock"
