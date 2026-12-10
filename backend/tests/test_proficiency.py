"""Which resume skills count half because they are only being learned or are basic."""
import pytest

from backend import analyzer, config, llm, parser, retriever, skills
from backend.proficiency import cue_words, learning_skills
from backend.schemas import Job, RequiredSkill, ResumeProfile
from backend.scripts import try_parser


def half(text: str) -> set[str]:
    return set(learning_skills(text, skills.match_skills(text)))


@pytest.mark.parametrize("text, expected", [
    ("Currently learning Docker and Kubernetes.", {"Docker", "Kubernetes"}),
    ("Familiar with AWS, GCP and Terraform", {"AWS", "GCP", "Terraform"}),
    ("Technologies I am familiar with include Docker and Jenkins", {"Docker", "Jenkins"}),
    ("Exploring LangChain for chatbots", {"LangChain"}),
    ("Basic SQL, advanced Python", {"SQL"}),
    ("Basic knowledge of HTML/CSS", {"HTML", "CSS"}),
    ("Python, Docker (basic), Git", {"Docker"}),
    ("Docker (familiar), Kubernetes (exposure), Linux (daily use)", {"Docker", "Kubernetes"}),
    ("Rust - learning, Go", {"Rust"}),
    ("SQL basics", {"SQL"}),
    ("Proficient: Python, SQL. Familiar: Docker, AWS", {"Docker", "AWS"}),
    ("Familiar with Docker, Helm, and Terraform", {"Docker", "Terraform"}),
    ("Exposure to cloud platforms (AWS, Azure)", {"AWS", "Azure"}),
    ("Beginner in Rust and Go", {"Rust", "Go"}),
    ("Learning Rust while building services in Go", {"Rust"}),
    ("Familiar with Docker, Python expert", {"Docker"}),
    ("Familiar with Docker, built APIs in Python", {"Docker"}),
    ("Hoping to learn Kafka", {"Kafka"}),
    ("CURRENTLY LEARNING\n- Rust\n- Kubernetes\n\nPROJECTS\n- Wrote a parser in Python", {"Rust", "Kubernetes"}),
    ("Familiar With\nDocker, AWS\nSKILLS\nPython, SQL", {"Docker", "AWS"}),
])
def test_hedged_skills_are_found(text, expected):
    assert half(text) == expected


@pytest.mark.parametrize("text", [
    "Machine Learning with PyTorch",
    "Deep learning, NLP and scikit-learn",
    "Built an e-learning platform with React",
    "Built a learning management system in Django",
    "Created a tool for learning SQL",
    "Wrote Visual Basic and SQL macros",
    "Taught basic Python to 30 students",
    "Tuned the TensorFlow: learning rate schedule",
    "Explored sales data with Pandas",
])
def test_words_that_only_look_like_hedges(text):
    assert half(text) == set()


def test_a_plain_statement_elsewhere_gives_full_credit():
    assert half("Familiar with Docker.\n- Deployed services with Docker") == set()
    assert half("Learning Python\nSKILLS\nPython, SQL") == set()
    assert half("Built a basic REST API with FastAPI") == {"REST APIs"}  # "basic" does not reach FastAPI


def test_unknown_skills_can_be_hedged_too():
    assert learning_skills("Currently learning Streamlit", ["Streamlit"]) == ["Streamlit"]
    assert learning_skills("Built a Streamlit app", ["Streamlit"]) == []
    assert learning_skills("nothing relevant", ["Streamlit"]) == []


def test_cue_words_skip_machine_learning():
    assert cue_words("Machine learning models") == []
    assert cue_words("Hoping to learn Kafka") == ["learn"]


# ---------------------------------------------------------------- in the analysis

def need(*pairs: str) -> list[RequiredSkill]:
    return [RequiredSkill(skill=p.split(":")[0], importance=p.split(":")[1]) for p in pairs]


def test_learning_skill_counts_half():
    # Python 3 + Docker 3*0.5 = 4.5 of 6 = 75
    result = analyzer.score_skills(need("Python:high", "Docker:high"), ["Python", "Docker"], ["Docker"])
    assert result.score == 75 and result.matched == ["Python"]
    assert [(p.skill, p.via, p.basis) for p in result.partial] == [("Docker", "Docker", "learning")]


def test_learning_skill_earns_no_related_credit():
    result = analyzer.score_skills(need("Deep Learning:high"), ["PyTorch"], ["PyTorch"])
    assert result.score == 0 and [m.skill for m in result.missing] == ["Deep Learning"]


RESUME = """SKILLS
Python, SQL
Currently learning: Docker, PyTorch

PROJECTS
- Built reports with Python and SQL
"""


def test_analysis_reports_learning_skills():
    index = retriever.JobIndex()
    index.add([Job(job_id="j", title="Developer", company="C", description="Python, Docker, Deep Learning.",
                   required_skills=need("Python:high", "Docker:medium", "Deep Learning:low"))])
    llm.set_mock_response(ResumeProfile, {"skills": ["Python", "SQL", "Docker", "PyTorch"]})
    result = analyzer.analyze(RESUME, index=index)
    match = result.matches[0]
    assert result.learning_skills == ["Docker", "PyTorch"]
    assert match.score == 67  # (3 + 1) of 6 = 66.7; learning PyTorch gives nothing toward Deep Learning
    assert [(p.skill, p.basis) for p in match.partial_skills] == [("Docker", "learning")]
    assert [m.skill for m in match.missing_skills] == ["Deep Learning"]


@pytest.mark.parametrize("llm_works", [True, False])
def test_skill_extraction_marks_them(llm_works):
    if llm_works:
        llm.set_mock_response(ResumeProfile, {"skills": ["Python", "SQL", "docker", "torch"]})
    result = parser.extract_profile(RESUME)
    assert result.method == ("llm" if llm_works else "taxonomy")
    assert result.learning == ["Docker", "PyTorch"]


def test_try_parser_shows_them(tmp_path, capsys):
    resume = tmp_path / "resume.txt"
    resume.write_text(RESUME, encoding="utf-8")
    assert try_parser.main(["x", str(resume)]) == 0
    out = capsys.readouterr().out
    assert "Docker (learning/basic: counts half)" in out and "Python (learning" not in out
    assert config.LLM_PROVIDER == "mock"
