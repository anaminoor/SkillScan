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


def test_the_prompt_examples_pass_the_validator_and_are_more_than_a_swap():
    for before, tools, after in rewriter.EXAMPLES:
        assert f'"{before}"' in rewriter._PROMPT and f'-> "{after}"' in rewriter._PROMPT
        assert rewriter.check_rewrite(before, after, list(tools)) == [], after
        assert not rewriter.only_swaps(before, after), after


def test_mock_data_bullets_pass_the_validator():
    data = json.loads((config.ROOT / "mock_data.json").read_text(encoding="utf-8"))
    for m in data["matches"]:
        for b in m["bullets"]:
            assert rewriter.check_rewrite(b["original"], b["suggested"]) == [], b["suggested"]
            assert rewriter.only_swaps(b["original"], b["suggested"]) == (b["status"] != "reworded"), b["suggested"]


# ---------------------------------------------------------------- skills from the bullet's own heading

SALES_LINE = "Analyzed a public sales dataset and presented findings as charts"
SALES_TOOLS = ["Data analysis", "Python", "Pandas"]  # from "Sales Data Analysis (Python, Pandas)"


@pytest.mark.parametrize("suggested", [
    "Analyzed a public sales dataset with Python and Pandas and presented findings as charts",
    "Used Python to analyze a public sales dataset and presented findings as charts",
    "Analyzed a public sales dataset in Pandas, presenting findings as charts",
])
def test_a_rewrite_may_name_the_skills_on_its_own_heading(suggested):
    assert rewriter.check_rewrite(SALES_LINE, suggested, SALES_TOOLS) == []
    assert "adds skills" in "; ".join(rewriter.check_rewrite(SALES_LINE, suggested))  # not without the heading


@pytest.mark.parametrize("suggested, why", [
    ("Analyzed a public sales dataset with Python and SQL", "adds skills: SQL"),  # SQL is only in the skills list
    ("Analyzed a public sales dataset with PyTorch", "adds skills: PyTorch"),  # another project's heading
    ("Python and Pandas analysis of a public sales dataset", "starts with Python"),
    ("Analyzed a large public sales dataset with Python", "adds words that are not in the original: large"),
])
def test_a_heading_lends_its_skills_and_nothing_else(suggested, why):
    assert why in "; ".join(rewriter.check_rewrite(SALES_LINE, suggested, SALES_TOOLS))


def test_a_skills_line_or_a_hedged_heading_lends_no_skills():
    text = ("Skills: Python, SQL\n- Wrote a billing service for the team\n"
            "Languages & Tools: Go, Docker\n- Packaged the billing service for the team\n"
            "Docker practice (learning)\n- Packaged a small web app for the club\n"
            "Skill Tracker (React)\n- Created a habit tracking page for the club\n")
    assert rewriter.bullet_headings(text, ResumeProfile(skills=[])) == {
        "Wrote a billing service for the team": [],
        "Packaged the billing service for the team": [],
        "Packaged a small web app for the club": [],  # naming Docker would drop "learning"
        "Created a habit tracking page for the club": ["React"],  # a project, despite its name
    }


# ---------------------------------------------------------------- an aim is not a result

AIM = "Used data augmentation to improve accuracy on a small dataset"


@pytest.mark.parametrize("original, suggested, done", [
    (AIM, "Improved accuracy on a small dataset using data augmentation", "Improved"),
    (AIM, "Enhanced accuracy on a small dataset using data augmentation", "Enhanced"),
    (AIM, "Used data augmentation on a small dataset, improving accuracy", "improving"),
    ("Built a model to detect fraud", "Detected fraud with a model", "Detected"),
    ("Wrote a script to help reduce load time", "Helped reduce load time with a script", "reduce"),
    ("Tuned the model so it would improve recall", "Improved recall by tuning the model", "Improved"),
    # a number that is not a measured change does not show the aim was met
    ("Used caching to cut load time for 3 pages", "Cut load time for 3 pages using caching", "Cut"),
])
def test_an_aim_may_not_become_a_result(original, suggested, done):
    problems = "; ".join(rewriter.check_rewrite(original, suggested))
    assert f'states "{done}" as done' in problems, problems


@pytest.mark.parametrize("original, suggested", [
    # the original gives the result
    ("Used caching to cut page load time by 40%", "Cut page load time by 40% using caching"),
    ("Used indexes to reduce query time from 2 s to 0.5 s", "Reduced query time from 2 s to 0.5 s using indexes"),
    ("Improved accuracy on a small dataset using data augmentation", "Used data augmentation to improve accuracy"),
    ("Helped reduce load time with caching", "Helped reduce load time using caching"),
    # the aim stays an aim
    (AIM, "Used data augmentation on a small dataset to improve accuracy"),
    (AIM, "Used data augmentation for improving accuracy on a small dataset"),
    ("Wrote a tool to cut costs", "Wrote a cost-cutting tool"),
    ("Built a model to detect fraud", "Built a model for fraud detection"),
    # making and doing verbs are not outcomes: the classifier was built
    ("Used PyTorch to build a classifier", "Built a classifier using PyTorch"),
    ("Built a tool in Python to sort photos", "Built a Python tool to sort photos"),
])
def test_a_stated_result_or_a_kept_aim_passes(original, suggested):
    assert rewriter.check_rewrite(original, suggested) == []


# ---------------------------------------------------------------- a swap is not a rewording

@pytest.mark.parametrize("original, suggested, swaps", [
    (SALES_LINE, "Examined a public sales dataset and presented findings as charts", True),
    (SALES_LINE, "Examined a public sales dataset, presenting findings as charts", True),
    (SALES_LINE, SALES_LINE, True),
    ("Cleaned data with Pandas", "Cleaned the data using Pandas", True),
    ("Reduced build time by 40 percent", "Cut build time by 40%", True),
    (ORIGINAL, "Built a PyTorch image classifier", False),  # PyTorch moved to the front
    (SALES_LINE, "Analyzed a public sales dataset with Python and presented findings as charts", False),
    (SALES_LINE, "Analyzed a sales dataset and presented findings as charts", False),  # shorter
])
def test_only_swaps(original, suggested, swaps):
    assert rewriter.only_swaps(original, suggested) == swaps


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
        "Shipped the web app to the club": ["Web applications", "React", "Node.js", "MongoDB", "Docker"],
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
    assert bullets["j1"][0].status == "reworded"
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


SWAP = "Developed an image classifier using PyTorch"


@pytest.mark.parametrize("answers", [
    [reply(ORIGINAL)],  # unchanged twice
    [reply(SWAP)],  # a swap twice
    [reply(SWAP), reply(BAD)],  # a swap, then something invented
    [reply(BAD), reply(ORIGINAL)],
])
def test_a_bullet_with_nothing_but_a_swap_to_offer_is_already_relevant(answers):
    llm.set_mock_response(Advice, answers)
    only = rewriter.advise([job()])[0]["j1"][0]
    assert only.suggested == only.original == ORIGINAL
    assert only.status == "relevant" and only.reason == rewriter.RELEVANT_REASON
    assert llm.mock_call_count(Advice) == 2


def test_a_swap_is_asked_for_once_more(monkeypatch):
    prompts = recorded_prompts(monkeypatch)
    llm.set_mock_response(Advice, [reply(SWAP), reply(GOOD)])
    only = rewriter.advise([job()])[0]["j1"][0]
    assert only.suggested == GOOD and only.status == "reworded"
    assert "your last rewrite of bullet 1 was rejected: it " + rewriter.UNCHANGED in prompts[1]


def test_statuses(monkeypatch):
    llm.set_mock_response(Advice, reply(GOOD, "Led the sales data cleanup"))
    good, bad = rewriter.advise([job(bullets=(ORIGINAL, "Cleaned sales data with SQL"))])[0]["j1"]
    assert (good.status, bad.status) == ("reworded", "kept") and bad.reason == rewriter.KEPT_REASON


def test_the_bullets_own_heading_is_offered_and_checked(monkeypatch):
    prompts = recorded_prompts(monkeypatch)
    data_job = rewriter.JobContext(job_id="j1", title="Data Analyst", skills=["Python", "Pandas", "JavaScript"],
                                   bullets=[SALES, WEBSITE], missing=[])
    llm.set_mock_response(Advice, {"rewrites": [
        {"job_id": "j1", "bullet_id": 1,
         "suggested": "Analyzed a public sales dataset with Python and Pandas and presented findings as charts"},
        # Python is on the sales project's heading, not this one's
        {"job_id": "j1", "bullet_id": 2, "suggested": "Created a Python task management website for students"},
    ], "tips": []})
    sales, website = rewriter.advise([data_job], HEADINGS)[0]["j1"]
    assert sales.status == "reworded" and "Python, Pandas" in sales.reason
    assert website.status == "kept" and website.suggested == WEBSITE
    assert f"[1] {SALES} (its project names Data analysis, Python, Pandas)" in prompts[0]
    assert ("reword bullets 1 (may say it used Python, Pandas if they did that work), "
            "2 (may say it used JavaScript if they did that work)") in prompts[0]
    assert "adds skills: Python" in prompts[1]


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
    assert bullets["j1"][0].reason == rewriter.UNAVAILABLE_REASON and bullets["j1"][0].status == "kept"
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


def _clear_example(b: dict) -> None:
    """A saved example shown as Example output: it passes check_rewrite with its project's skills,
    and either says more than a reordering of the original's words, keeping all of them, or is
    the original itself, labelled already relevant."""
    original, suggested = b["original"], b["suggested"]
    assert rewriter.check_rewrite(original, suggested, b["project_skills"]) == [], suggested
    if b["status"] == "relevant":
        assert suggested == original and b["reason"] == rewriter.RELEVANT_REASON
        return
    assert b["status"] == "reworded"
    before, after = rewriter._content(original), rewriter._content(suggested)
    assert sorted(before) != sorted(after), f"only reorders: {suggested}"
    assert not [w for w in before if w not in after], f"drops a detail: {suggested}"


def test_demo_example_output_is_clear_passed_the_checks_and_names_real_jobs():
    """Demo mode shows these as Example output; they must belong to an indexed job of that title."""
    import json

    from backend import config
    from backend.scripts import seed_jobs

    saved = json.loads((config.ROOT / "frontend" / "data" / "example_rewrites.json").read_text(encoding="utf-8"))
    titles = {job.job_id: job.title for job in seed_jobs.load_jobs(seed_jobs.DEFAULT_SOURCE)[0]}
    assert saved["jobs"] and "fictional" in saved["source"]
    for job_id, job in saved["jobs"].items():
        assert titles[job_id] == job["title"]
        for b in job["bullets"]:
            _clear_example(b)
    assert sum(b["status"] == "reworded" for job in saved["jobs"].values() for b in job["bullets"]) >= 10


def test_the_sample_data_shows_its_bullets_as_written_with_a_clear_example_for_each_job():
    """The sample's bullets come as a scan returns them (untailored), and its Example output covers
    every sample job with bullets, the same bullets in the same order, each a clear rewrite."""
    import json

    from backend import config
    from backend.schemas import ResumeProfile

    mock = json.loads((config.ROOT / "mock_data.json").read_text(encoding="utf-8"))
    saved = json.loads((config.ROOT / "frontend" / "data" / "example_rewrites.json").read_text(encoding="utf-8"))
    headings = rewriter.bullet_headings(mock["resume_text"], ResumeProfile(skills=[]))
    with_bullets = {m["job_id"]: m for m in mock["matches"] if m["bullets"]}
    assert set(saved["sample"]["jobs"]) == set(with_bullets)
    for job_id, m in with_bullets.items():
        for b in m["bullets"]:
            assert b == rewriter.untailored(b["original"], headings[b["original"]]).model_dump()
        example = saved["sample"]["jobs"][job_id]
        assert example["title"] == m["title"]
        assert [b["original"] for b in example["bullets"]] == [b["original"] for b in m["bullets"]]
        for b in example["bullets"]:
            assert b["project_skills"] == headings[b["original"]]
            _clear_example(b)
    assert any(b["status"] == "reworded" for job in saved["sample"]["jobs"].values() for b in job["bullets"])
