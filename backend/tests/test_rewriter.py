"""The rewrite validator and the retry-then-keep-the-original behaviour."""
import json

import pytest

from backend import config, llm, rewriter
from backend.schemas import Advice, Experience, ResumeProfile

ORIGINAL = "Built an image classifier using PyTorch"


@pytest.mark.parametrize("original, suggested", [
    (ORIGINAL, "Built a PyTorch image classifier"),
    (ORIGINAL, "Used PyTorch to build an image classifier"),
    ("Cleaned and analysed sales data with Pandas and SQL", "Used SQL and Pandas for cleaning and analysing sales data"),
    ("Created REST endpoints with FastAPI for a student project", "Created FastAPI REST endpoints for a student project"),
    ("Trained models in sklearn", "Trained scikit-learn models"),
    ("Reduced build time by 40 percent", "Build time reduced by 40%"),
    ("Helped migrate 3 services to Docker", "Helped with the Docker migration of 3 services"),
    ("Analyzed customer data", "Analysed customer data"),
    # equivalent verbs
    (ORIGINAL, "Developed a PyTorch image classifier"),
    ("Used PyTorch to build a classifier", "Created a classifier using PyTorch"),
    ("Reduced build time by 40%", "Cut build time by 40%"),
    ("Cut load time by caching", "Reduced load time by caching"),
    ("Helped build a dashboard", "Helped develop a dashboard"),
    ("Designed, built and shipped a bot", "Designed, developed and shipped a bot"),
    ("Fixed bugs and improved logging", "Resolved bugs and enhanced logging"),
    ("Wrote unit tests with pytest", "Authored pytest unit tests"),
    ("Cleaned data with Pandas", "Leveraged Pandas, cleaned data"),
    ("Built a small app while learning React", "While learning React, developed a small app"),
])
def test_validator_accepts_rewording(original, suggested):
    assert rewriter.check_rewrite(original, suggested) == []


@pytest.mark.parametrize("original, suggested, why", [
    (ORIGINAL, "Built a PyTorch and TensorFlow image classifier", "adds skills: TensorFlow"),
    (ORIGINAL, "Built a PyTorch image classifier on Kubeflow", "Kubeflow"),
    (ORIGINAL, "Built a PyTorch image classifier with 95% accuracy", "adds numbers: 95%"),
    (ORIGINAL, "Developed and trained a PyTorch image classifier", "trained"),
    (ORIGINAL, "Built a PyTorch image classifier, improving accuracy", "improving, accuracy"),
    (ORIGINAL, "Led a team to build a PyTorch image classifier", "Led, team"),
    ("Fixed 3 bugs", "Fixed 30 bugs", "adds numbers: 30"),
    ("Cut load time by 40 ms", "Cut load time by 40%", "adds numbers: 40%"),
    ("Served 10 users", "Served 10+ users", "adds numbers: 10+"),
    ("Studied how machine controllers keep learning", "Studied machine learning controllers", "Machine Learning"),
    ("Created REST endpoints for a student project", "Created REST endpoints", "drops words that limit the claim: student"),
    ("Helped build a dashboard in Tableau", "Built a Tableau dashboard", "Helped"),
    ("Co-authored a report on SQL tuning", "Authored a report on SQL tuning", "Co"),
    ("Did not deploy the model", "Did deploy the model", "not"),
    (ORIGINAL, "   ", "is empty"),
    # synonyms do not open the door to bigger claims
    (ORIGINAL, "Designed a PyTorch image classifier", "Designed"),
    (ORIGINAL, "Built and developed a PyTorch image classifier", "developed"),
    ("Maintained the build pipeline", "Developed the pipeline", "Developed"),
    ("Tested a model built by a teammate", "Developed a model", "Developed"),
    ("Used the built-in profiler", "Developed a profiler", "Developed"),
    ("Helped build a dashboard", "Developed a dashboard", "Helped"),
    ("Reduced build time", "Improved build time", "Improved"),
    ("Cut costs by 10%", "Reduced costs by 20%", "adds numbers: 20%"),
    ("Built a classifier", "Developed a TensorFlow classifier", "adds skills: TensorFlow"),
    ("Built a tool for the club", "Developed a tool for the club, increasing engagement", "engagement"),
    # hedges stay, and stay on the same skill
    ("Exploring Kubernetes for deployment", "Used Kubernetes for deployment", "Exploring"),
    ("Currently learning Docker through side projects", "Used Docker through side projects", "learning"),
    ("Learning scikit-learn on public datasets", "Used scikit-learn on public datasets", "being learned or basic"),
    ("Built a small app while learning React", "Developed a small React app while learning",
     "no longer says these are being learned or basic: React"),
    ("Familiar with Terraform and wrote Python scripts", "Wrote Terraform scripts, familiar with Python", "Terraform"),
])
def test_validator_rejects_inventions(original, suggested, why):
    problems = rewriter.check_rewrite(original, suggested)
    assert problems and why in "; ".join(problems)


def test_the_prompt_lists_the_same_verbs_the_validator_allows():
    for group in rewriter.SYNONYMS:
        assert "/".join(group) in rewriter._PROMPT


def test_mock_data_bullets_pass_the_validator():
    data = json.loads((config.ROOT / "mock_data.json").read_text(encoding="utf-8"))
    for m in data["matches"]:
        for b in m["bullets"]:
            assert rewriter.check_rewrite(b["original"], b["suggested"]) == [], b["suggested"]


# ---------------------------------------------------------------- which bullets

def test_bullets_come_from_the_resume_not_the_model():
    text = ("SKILLS\n- Python, SQL, Git, Docker\n\nWORK\n- Helped build a billing service in Python\n"
            "Automated the nightly SQL report\n")
    profile = ResumeProfile(skills=[], experience=[Experience(bullets=[
        "build a billing service in Python",  # a fragment: the whole line is used
        "Automated the nightly SQL report.",  # no bullet marker in the resume
        "Led the platform team",  # not in the resume at all
    ])])
    assert rewriter.resume_bullets(text, profile) == [
        "Helped build a billing service in Python",
        "Automated the nightly SQL report",
    ]


def test_relevant_bullets_are_those_naming_the_jobs_skills():
    bullets = ["Wrote documentation for the club", "Queried data with SQL", "Built Python and SQL reports"]
    assert rewriter.relevant_bullets(bullets, ["Python", "SQL"]) == [bullets[2], bullets[1]]
    assert rewriter.relevant_bullets(bullets, ["Docker"]) == []


# ---------------------------------------------------------------- retry and fallback

def job(job_id="j1", bullets=(ORIGINAL,), missing=("Docker",)):
    return rewriter.JobContext(job_id=job_id, title="ML Engineer", skills=["PyTorch"],
                               bullets=list(bullets), missing=list(missing))


def reply(*suggestions: str, tips=({"skill": "Docker", "suggestion": "Containerize one project."},)) -> dict:
    return {"rewrites": [{"job_id": "j1", "bullet_id": i, "suggested": s} for i, s in enumerate(suggestions, 1)],
            "tips": list(tips)}


GOOD = "Built a PyTorch image classifier"
BAD = "Deployed a production PyTorch image classifier"


def test_good_rewrite_takes_one_call():
    llm.set_mock_response(Advice, reply(GOOD))
    bullets, tips = rewriter.advise([job()])
    assert bullets["j1"][0].suggested == GOOD and "PyTorch" in bullets["j1"][0].reason
    assert tips == {"Docker": "Containerize one project."}
    assert llm.mock_call_count(Advice) == 1


@pytest.mark.parametrize("first", [reply(BAD), "not json", reply()])
def test_bad_first_answer_is_retried_once(first):
    llm.set_mock_response(Advice, [first, reply(GOOD)])
    bullets, _ = rewriter.advise([job()])
    assert bullets["j1"][0].suggested == GOOD
    assert llm.mock_call_count(Advice) == 2


@pytest.mark.parametrize("answer", [reply(BAD), "not json"])
def test_two_bad_answers_keep_the_original(answer):
    llm.set_mock_response(Advice, answer)
    bullets, tips = rewriter.advise([job()])
    only = bullets["j1"][0]
    assert only.suggested == only.original == ORIGINAL and only.reason == rewriter.KEPT_REASON
    assert tips["Docker"]
    assert llm.mock_call_count(Advice) == 2


def test_only_the_rejected_bullet_is_asked_again(monkeypatch):
    second = "Cleaned sales data with SQL"
    prompts = []
    real = llm.generate_json
    monkeypatch.setattr(llm, "generate_json", lambda p, s, fast=False: prompts.append(p) or real(p, s, fast))
    llm.set_mock_response(Advice, [reply(GOOD, "Led the sales data cleanup"), {
        "rewrites": [{"job_id": "j1", "bullet_id": 2, "suggested": "Led again"}], "tips": []}])
    bullets, _ = rewriter.advise([job(bullets=(ORIGINAL, second))])
    assert [b.suggested for b in bullets["j1"]] == [GOOD, second]
    assert ORIGINAL not in prompts[1] and second in prompts[1]
    assert "was rejected" in prompts[1] and "Led" in prompts[1]


def test_llm_unavailable_keeps_originals_without_retrying(monkeypatch):
    calls = []

    def fail(prompt, schema, fast=False):
        calls.append(1)
        raise llm.LLMError("no key")

    monkeypatch.setattr(llm, "generate_json", fail)
    bullets, tips = rewriter.advise([job()])
    assert bullets["j1"][0].suggested == ORIGINAL and tips == {"Docker": rewriter.default_tip("Docker")}
    assert bullets["j1"][0].reason == rewriter.UNAVAILABLE_REASON
    assert len(calls) == 1


def test_all_jobs_share_one_call_and_nothing_to_do_means_none():
    llm.set_mock_response(Advice, {"rewrites": [
        {"job_id": "a", "bullet_id": 1, "suggested": GOOD},
        {"job_id": "b", "bullet_id": 1, "suggested": ORIGINAL},
        {"job_id": "zzz", "bullet_id": 9, "suggested": "ignored"},
    ], "tips": []})
    bullets, _ = rewriter.advise([job("a"), job("b")])
    assert llm.mock_call_count(Advice) == 1
    assert bullets["a"][0].suggested == GOOD and bullets["b"][0].reason == rewriter.KEPT_REASON

    llm.set_mock_response(Advice, reply())
    assert rewriter.advise([job(bullets=(), missing=())]) == ({"j1": []}, {})
    assert llm.mock_call_count(Advice) == 0
