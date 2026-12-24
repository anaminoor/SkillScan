"""Scoring math (worked out by hand) and the end-to-end analysis on the mock LLM."""
import json
import logging
import re

import pytest

from backend import analyzer, config, llm, retriever, rewriter, skills
from backend.schemas import Advice, Job, JobSkills, RequiredSkill, ResumeProfile
from backend.scripts import try_analyzer

SECRET = "zebraprivate9137"

RESUME = f"""Sam Sample {SECRET}

SKILLS
Python, PyTorch, SQL

PROJECTS
- Built an image classifier using PyTorch
- Cleaned sales data with SQL for a class project
"""


def need(*pairs: str) -> list[RequiredSkill]:
    """need("Python:high", "Docker:low")"""
    return [RequiredSkill(skill=p.split(":")[0], importance=p.split(":")[1]) for p in pairs]


# ---------------------------------------------------------------- scoring math

@pytest.mark.parametrize("required, have, score", [
    # 3 of 3+2+1 = 6
    (need("Python:high", "Docker:medium", "Redis:low"), ["Python"], 50),
    # same one match, but it is the least important: 1/6 = 16.67
    (need("Python:high", "Docker:medium", "Redis:low"), ["Redis"], 17),
    # high is worth three times low: 3/4 and 1/4
    (need("Python:high", "Redis:low"), ["Python"], 75),
    (need("Python:high", "Redis:low"), ["Redis"], 25),
    # related counts half: Deep Learning 3*0.5 + Python 1 = 2.5 of 4 = 62.5, rounded up
    (need("Deep Learning:high", "Python:low"), ["PyTorch", "Python"], 63),
    # related only: 2*0.5 of 2+2 = 25
    (need("Deep Learning:medium", "Docker:medium"), ["PyTorch"], 25),
    (need("Python:high", "SQL:low"), ["python", "sql", "Docker"], 100),
    (need("Python:high"), [], 0),
])
def test_score_by_hand(required, have, score):
    assert analyzer.score_skills(required, have).score == score


def test_categories_critical_gaps_and_order():
    result = analyzer.score_skills(
        need("Redis:low", "Python:high", "Docker:high", "Deep Learning:medium", "Kafka:medium", "AWS:high"),
        ["Python", "PyTorch"],
    )
    assert result.matched == ["Python"]
    assert [(p.skill, p.via, p.importance) for p in result.partial] == [("Deep Learning", "PyTorch", "medium")]
    assert [m.skill for m in result.missing] == ["Docker", "AWS", "Kafka", "Redis"]  # high first
    assert result.score == 29  # (3 + 1) of 14 = 28.57


def test_related_skills_are_one_way_and_a_full_match_wins():
    assert analyzer.score_skills(need("PyTorch:high"), ["Deep Learning"]).score == 0
    result = analyzer.score_skills(need("Deep Learning:high"), ["PyTorch", "Deep Learning"])
    assert result.score == 100 and not result.partial


def test_related_map_only_names_taxonomy_skills():
    names = {e["name"] for e in skills.load_taxonomy()}
    for entry in skills.load_taxonomy():
        assert set(entry.get("related", [])) <= names - {entry["name"]}, entry["name"]
    assert "Deep Learning" in skills.related_to("pytorch")


def test_resume_skills_ignore_what_the_model_inferred():
    profile = ResumeProfile(skills=["Python", "Kubernetes", "pytorch"])
    found = analyzer.resume_skills("Python and PyTorch work, plus SQL", profile)
    assert found == ["Python", "PyTorch", "SQL"]


def test_mock_data_agrees_with_the_scoring():
    """The demo must never show numbers the real analyzer would not produce."""
    data = json.loads((config.ROOT / "mock_data.json").read_text(encoding="utf-8"))
    for m in data["matches"]:
        result = analyzer.score_skills(need(*(f'{r["skill"]}:{r["importance"]}' for r in m["required_skills"])),
                                       data["resume_skills"])
        assert result.score == m["score"], m["job_id"]
        assert result.matched == m["matched_skills"], m["job_id"]
        assert [p.model_dump() for p in result.partial] == m["partial_skills"], m["job_id"]
        assert [r.skill for r in result.missing] == [g["skill"] for g in m["missing_skills"]], m["job_id"]
        assert m["critical_gaps"] == [g["skill"] for g in m["missing_skills"] if g["importance"] == "high"]


# ---------------------------------------------------------------- end to end

@pytest.fixture
def index():
    idx = retriever.JobIndex()
    idx.add([
        # Reads almost like the resume, but asks for skills it does not have.
        Job(job_id="similar", title="Image classifier builder", company="A",
            description="Built an image classifier. Cleaned sales data for a class project.",
            required_skills=need("Kubernetes:high", "Terraform:high", "Python:low")),
        # Shares few words, but the skills line up.
        Job(job_id="fits", title="Research engineer", company="B",
            description="Our laboratory needs Python, PyTorch, Deep Learning and Docker.",
            required_skills=need("Python:high", "PyTorch:high", "Deep Learning:medium", "Docker:low")),
        Job(job_id="noskills", title="Greeter", company="C", description="Welcome visitors with a smile."),
    ])
    return idx


def test_ranking_follows_skills_not_similarity(index, monkeypatch):
    # Embedding retrieval puts "similar" first; the hybrid would already put "fits" first.
    monkeypatch.setattr(retriever, "METHOD", retriever.EMBEDDING)
    by_similarity = [r.job.job_id for r in index.search(RESUME)]
    assert by_similarity.index("similar") < by_similarity.index("fits")

    result = analyzer.analyze(RESUME, index=index)
    assert [m.job_id for m in result.matches] == ["fits", "similar"]  # nothing to score in "noskills"
    fits, similar = result.matches
    assert fits.score == 78  # (3 + 3 + 1) of 9 = 77.8
    assert similar.score == 14  # 1 of 7 = 14.3
    assert fits.matched_skills == ["Python", "PyTorch"]
    assert [(p.skill, p.via) for p in fits.partial_skills] == [("Deep Learning", "PyTorch")]
    assert [(g.skill, g.importance) for g in fits.missing_skills] == [("Docker", "low")]
    assert similar.critical_gaps == ["Kubernetes", "Terraform"] and fits.critical_gaps == []
    assert all(g.suggestion for m in result.matches for g in m.missing_skills)
    assert "similarity" not in result.model_dump_json()


def test_scoring_needs_no_llm(index):
    """No mock responses registered: every LLM call fails, and the analysis still works."""
    result = analyzer.analyze(RESUME, index=index)
    assert result.matches[0].score == 78
    assert llm.mock_call_count(JobSkills) == 0  # job skills come from the index, not a new call
    bullets = result.matches[0].bullets
    assert bullets and all(b.suggested == b.original for b in bullets)


def test_a_scan_asks_no_llm_and_returns_bullets_as_written(index, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("a scan asked the LLM")

    monkeypatch.setattr(llm, "generate_json", refuse)
    fits = analyzer.analyze(RESUME, index=index).matches[0]
    first = fits.bullets[0]
    assert first.original == first.suggested == "Built an image classifier using PyTorch"
    assert first.status == "original" and first.reason == rewriter.NOT_TAILORED_REASON
    assert fits.missing_skills[0].suggestion == rewriter.default_tip("Docker")


def test_a_job_skill_stored_under_an_alias_matches_its_skill(index):
    """Stored before the taxonomy knew it, "Time series analysis" now reads as Time series."""
    index.add([Job(job_id="ts", title="Forecaster", company="F", description="Forecasting.",
                   required_skills=need("Time series analysis:high"))])
    match = next(m for m in analyzer.analyze(RESUME + "- Built time series models\n", index=index).matches
                 if m.job_id == "ts")
    assert match.score == 100 and match.matched_skills == ["Time series"]


HEADED = """Alex Example

PROJECTS
Image Classifier (PyTorch)
- Built an image classifier using PyTorch to sort leaf photos
- Used data augmentation on a small dataset
Sales Data Analysis (Python)
- Analyzed a public sales dataset and presented findings as charts
"""


def test_every_job_gets_its_most_relevant_bullets(index):
    """Skills named only on a project's heading count for its bullets, so no job is left without any."""
    result = analyzer.analyze(HEADED, index=index)
    chosen = {m.job_id: [b.original for b in m.bullets] for m in result.matches}
    assert chosen["fits"][0] == "Built an image classifier using PyTorch to sort leaf photos"  # names PyTorch itself
    assert len(chosen["fits"]) == 3
    assert chosen["similar"] == ["Analyzed a public sales dataset and presented findings as charts"]  # Python only


def test_a_rewrite_may_name_the_skills_on_its_own_projects_heading(index, monkeypatch):
    """The scan gives each bullet its project's skills; tailoring one job may use only those."""
    sales = "Analyzed a public sales dataset and presented findings as charts"
    result = {m.job_id: m for m in analyzer.analyze(HEADED, index=index).matches}
    sent = next(b for b in result["similar"].bullets if b.original == sales)
    assert sent.project_skills == ["Data analysis", "Python"]
    prompts = []

    def answer(prompt, schema, fast=False):
        prompts.append(prompt)
        job = re.search(r"job_id (\w+)", prompt).group(1)
        tool = "Python" if job == "similar" else "PyTorch"  # PyTorch is on the classifier's heading, not this one's
        return Advice.model_validate({"rewrites": [
            {"job_id": job, "bullet_id": 1, "suggested": f"Analyzed a public sales dataset with {tool} and presented findings as charts"},
        ], "tips": []})

    monkeypatch.setattr(llm, "generate_json", answer)
    similar = rewriter.tailor("similar", "Data scientist", ["Python"], [(sales, sent.project_skills)])[0]
    assert f"{sales} (its project names Data analysis, Python)" in prompts[0]
    assert similar.status == "reworded" and similar.suggested.endswith("with Python and presented findings as charts")
    fits = rewriter.tailor("fits", "Research engineer", ["Python", "PyTorch"], [(sales, sent.project_skills)])[0]
    assert fits.status == "kept" and fits.suggested == sales


def test_output_has_the_same_shape_as_the_mock_data(index):
    result = analyzer.analyze(RESUME, index=index).model_dump()
    mock = json.loads((config.ROOT / "mock_data.json").read_text(encoding="utf-8"))
    assert set(result) == set(mock)
    assert set(result["matches"][0]) == set(mock["matches"][0])
    assert set(result["matches"][0]["diff"]) == set(mock["matches"][0]["diff"])
    assert set(result["matches"][0]["bullets"][0]) == set(mock["matches"][0]["bullets"][0])
    for m in result["matches"]:
        for pair in m["diff"]["matched"] + m["diff"]["partial"]:
            assert pair["resume"] in result["resume_text"] and pair["jd"] in m["jd_text"]
        assert all(phrase in m["jd_text"] for phrase in m["diff"]["missing"])


def test_skills_outside_the_taxonomy_still_match(index):
    index.add([Job(job_id="app", title="App builder", company="D", description="Streamlit dashboards.",
                   required_skills=need("Streamlit:high"))])
    result = analyzer.analyze(RESUME + "- Shipped a Streamlit demo\n", index=index)
    assert next(m for m in result.matches if m.job_id == "app").score == 100
    assert "Streamlit" in result.resume_skills


def test_job_indexed_without_skills_is_read_by_keyword():
    idx = retriever.JobIndex()
    idx.add([Job(job_id="old", title="Python developer", company="E",
                 description="Requirements\n- Python and Docker")])
    match = analyzer.analyze(RESUME, index=idx).matches[0]
    assert match.score == 50 and match.matched_skills == ["Python"] and match.critical_gaps == ["Docker"]


def test_empty_index(tmp_path):
    result = analyzer.analyze(RESUME)
    assert result.matches == [] and "Python" in result.resume_skills


def test_resume_text_is_never_logged_or_stored(index, tmp_path, caplog):
    caplog.set_level(logging.DEBUG)
    llm.set_mock_response(Advice, "not json")
    analyzer.analyze(RESUME, index=index)
    assert SECRET not in caplog.text
    stored = b"".join(p.read_bytes() for p in (tmp_path / "chroma").rglob("*") if p.is_file())
    assert b"laboratory" in stored and SECRET.encode() not in stored


def test_try_analyzer_prints_scores_but_not_resume_text(index, tmp_path, capsys):
    resume = tmp_path / "resume.txt"
    resume.write_text(RESUME, encoding="utf-8")
    assert try_analyzer.main(["x", str(resume)]) == 0
    out = capsys.readouterr().out
    assert " 78  Research engineer" in out and "Deep Learning (via PyTorch)" in out
    assert SECRET not in out and "image classifier using" not in out
