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
    # a bullet that already led with its tool may keep doing so
    ("Python scripts that clean survey data", "Python scripts to clean survey data"),
    ("Helped a team of three plan and track milestones", "Helped plan and track milestones with a team of three"),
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
    # the person stays the one who acted, still under any limiting verb they led with
    (ORIGINAL, "PyTorch built an image classifier", "starts with PyTorch, as if it did the work"),
    (ORIGINAL, "PyTorch image classifier built for a project", "starts with PyTorch"),
    ("Helped a team of three plan and track milestones", "Planned and tracked milestones, helping a team of three",
     'no longer starts with "Helped"'),
    ("Assisted the lead with SQL reports", "SQL reports, assisted by the lead", 'no longer starts with "Assisted"'),
])
def test_validator_rejects_inventions(original, suggested, why):
    problems = rewriter.check_rewrite(original, suggested)
    assert problems and why in "; ".join(problems)


def test_the_prompt_lists_the_same_verbs_the_validator_allows():
    for group in rewriter.SYNONYMS:
        assert "/".join(group) in rewriter._PROMPT


def test_the_prompt_examples_pass_the_validator():
    for before, after in rewriter.EXAMPLES:
        assert f'"{before}" -> "{after}"' in rewriter._PROMPT
        assert rewriter.check_rewrite(before, after) == [], after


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


PROJECTS = """Alex Example
SKILLS
Python, C, Java, SQL, Git, Pandas
PROJECTS
Image Classifier (PyTorch)
- Built an image classifier using PyTorch to sort leaf photos
- Used data augmentation to improve accuracy on a small dataset
Student Task Tracker (HTML, CSS, JavaScript)
- Created a task management website for students
Sales Data Analysis (Python, Pandas)
- Analyzed a public sales dataset and presented findings as charts
"""
HEADINGS = rewriter.bullet_headings(PROJECTS, ResumeProfile(skills=[]))
CLASSIFIER, AUGMENTATION, WEBSITE, SALES = HEADINGS


def test_bullets_carry_the_skills_of_the_heading_they_sit_under():
    assert HEADINGS == {
        CLASSIFIER: ["PyTorch"],
        AUGMENTATION: ["PyTorch"],
        WEBSITE: ["HTML", "CSS", "JavaScript"],
        SALES: ["Data analysis", "Python", "Pandas"],
    }
    assert rewriter.resume_bullets(PROJECTS, ResumeProfile(skills=[])) == list(HEADINGS)


def test_a_skills_list_or_a_paragraph_is_not_a_heading():
    text = ("Python, SQL, Docker, Kubernetes, Linux\n- Wrote a billing service for the team\n"
            "I like " + "building small things with Python and Go " * 4 + "\n- Wrote a second service for the team\n"
            "Web App (React, Node.js, MongoDB, Docker)\n- Shipped the web app to the club\n")
    assert rewriter.bullet_headings(text, ResumeProfile(skills=[])) == {
        "Wrote a billing service for the team": [],
        "Wrote a second service for the team": [],
        "Shipped the web app to the club": ["React", "Node.js", "MongoDB", "Docker"],
    }


def test_a_skill_the_bullet_names_counts_double_its_heading_once():
    # CLASSIFIER names PyTorch (3 x 2); SALES sits under Python and Pandas (3 + 2); AUGMENTATION under PyTorch (3)
    wanted = {"PyTorch": 3, "Python": 3, "Pandas": 2}
    assert rewriter.relevant_bullets(list(HEADINGS), wanted, HEADINGS) == [CLASSIFIER, SALES, AUGMENTATION]
    assert rewriter.relevant_bullets(list(HEADINGS), {"JavaScript": 2}, HEADINGS) == [WEBSITE]
    assert rewriter.relevant_bullets(list(HEADINGS), {"Python": 1, "SQL": 1}, {}) == []  # no headings known


def test_at_most_three_bullets_and_ties_go_to_the_most_similar():
    everything = {"PyTorch": 3, "Python": 3, "Pandas": 2, "JavaScript": 2}
    assert len(rewriter.relevant_bullets(list(HEADINGS), everything, HEADINGS)) == rewriter.MAX_BULLETS_PER_JOB
    tie = {"HTML": 1, "Python": 1}  # one point each for WEBSITE and SALES
    assert rewriter.relevant_bullets(list(HEADINGS), tie, HEADINGS) == [WEBSITE, SALES]  # resume order
    similarity = {CLASSIFIER: 0.1, AUGMENTATION: 0.2, WEBSITE: 0.1, SALES: 0.8}
    assert rewriter.relevant_bullets(list(HEADINGS), tie, HEADINGS, similarity) == [SALES, WEBSITE]


def test_a_job_no_bullet_relates_to_still_gets_the_most_similar_one():
    similarity = {CLASSIFIER: 0.1, AUGMENTATION: 0.2, WEBSITE: 0.6, SALES: 0.3}
    assert rewriter.relevant_bullets(list(HEADINGS), {"Go": 3}, HEADINGS, similarity) == [WEBSITE]
    assert rewriter.relevant_bullets(list(HEADINGS), {"Go": 3}, HEADINGS) == []  # nothing to rank by
    assert rewriter.relevant_bullets([], {"Go": 3}, {}, {}) == []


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


def recorded_prompts(monkeypatch) -> list[str]:
    prompts: list[str] = []
    real = llm.generate_json
    monkeypatch.setattr(llm, "generate_json", lambda p, s, fast=False: prompts.append(p) or real(p, s, fast))
    return prompts


def test_an_unchanged_bullet_is_asked_for_once_more(monkeypatch):
    prompts = recorded_prompts(monkeypatch)
    llm.set_mock_response(Advice, [reply(ORIGINAL), reply(GOOD)])
    bullets, _ = rewriter.advise([job()])
    assert bullets["j1"][0].suggested == GOOD and len(prompts) == 2
    assert rewriter.UNCHANGED in prompts[1]


def test_a_bullet_unchanged_twice_is_kept_as_written():
    llm.set_mock_response(Advice, reply(ORIGINAL))
    only = rewriter.advise([job()])[0]["j1"][0]
    assert only.suggested == ORIGINAL and only.reason == rewriter.KEPT_REASON
    assert llm.mock_call_count(Advice) == 2


def test_the_prompt_says_which_skill_a_bullet_can_lead_with(monkeypatch):
    prompts = recorded_prompts(monkeypatch)
    llm.set_mock_response(Advice, reply(GOOD, "Cleaned sales data with SQL for a club"))
    rewriter.advise([job(bullets=(ORIGINAL, "Cleaned sales data with SQL"))])  # the job asks for PyTorch only
    assert "reword bullets 1 (lead with PyTorch), 2" in prompts[0]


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
        {"job_id": "b", "bullet_id": 1, "suggested": "Developed a PyTorch image classifier"},
        {"job_id": "zzz", "bullet_id": 9, "suggested": "ignored"},
    ], "tips": []})
    bullets, _ = rewriter.advise([job("a"), job("b")])
    assert llm.mock_call_count(Advice) == 1
    assert bullets["a"][0].suggested == GOOD and bullets["b"][0].suggested.startswith("Developed")

    llm.set_mock_response(Advice, reply())
    assert rewriter.advise([job(bullets=(), missing=())]) == ({"j1": []}, {})
    assert llm.mock_call_count(Advice) == 0
