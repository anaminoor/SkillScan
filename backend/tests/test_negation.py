"""Skills a resume says its owner lacks ("no experience with React") are not claims:
not in skill extraction, keyword matching, scoring or the text that is embedded."""
import pytest

from backend import analyzer, llm, parser, proficiency, retriever, skills
from backend.schemas import Job, RequiredSkill, ResumeProfile
from backend.tests.fakes import fake_embed


def stated(text: str) -> list[str]:
    return skills.match_skills(proficiency.without_negated(text))


# ---------------------------------------------------------------- the rule

def test_no_experience_with_react_but_built_apps_in_vue():
    text = "No experience with React, but built apps in Vue"
    assert skills.match_skills(text) == ["React", "Vue"]  # plain matching is fooled
    assert stated(text) == ["Vue"]
    assert proficiency.negated_skills(text, ["React", "Vue"]) == ["React"]


@pytest.mark.parametrize("text, kept", [
    ("No experience with cloud platforms, Docker or Kubernetes", []),  # list starts with a non-skill
    ("No experience with React yet; my front ends use plain JavaScript", ["JavaScript"]),
    ("Not familiar with AWS. Built a Flask app.", ["Flask"]),
    ("Never used Java or C++, only Python", ["Python"]),
    ("I have not used Kubernetes and Terraform", []),
    ("Haven't worked with Go", []),
    ("No prior professional experience in Rust", []),
    ("Machine learning with PyTorch; no knowledge of TensorFlow", ["Machine Learning", "PyTorch"]),
])
def test_negated_phrases_are_dropped(text, kept):
    assert stated(text) == kept


@pytest.mark.parametrize("text", [
    "No experience required: built React apps",  # not about a skill
    "Familiar with Linux",  # a hedge, not a negation: half credit elsewhere
    "Machine learning with PyTorch",
    "No experience with team leadership yet",  # names no skill: left alone
])
def test_text_without_a_negated_skill_is_unchanged(text):
    assert proficiency.without_negated(text) == text


def test_a_skill_also_stated_elsewhere_is_kept():
    text = "No professional experience with Docker; used Docker in a class project"
    assert stated(text) == ["Docker"]
    assert proficiency.negated_skills(text, ["Docker"]) == []


def test_blanking_keeps_length_and_line_breaks():
    text = "SKILLS\nPython\nNo experience with React\nVue"
    blanked = proficiency.without_negated(text)
    assert len(blanked) == len(text) and blanked.split("\n")[0::3] == ["SKILLS", "Vue"]
    assert "React" not in blanked and blanked.count("\n") == text.count("\n")


# ---------------------------------------------------------------- where it applies

RESUME = """Riley Example
- Built a blog with Django and wrote a bot in Node.js
- No experience with React yet; my front ends use plain JavaScript
- No experience with cloud platforms, Docker or Kubernetes
"""


def test_keyword_fallback_extraction_ignores_negated_skills():
    llm.set_mock_response(ResumeProfile, ["not json", "still not json"])  # LLM unusable
    result = parser.extract_profile(RESUME)
    assert result.method == "taxonomy"
    assert {"Django", "Node.js", "JavaScript"} <= set(result.profile.skills)
    assert not {"React", "Docker", "Kubernetes"} & set(result.profile.skills)


def test_llm_extraction_drops_negated_skills_the_model_listed():
    llm.set_mock_response(ResumeProfile, {
        "skills": ["Django", "React", "Docker"],
        "projects": [{"name": "Blog", "skills": ["Django", "Kubernetes"], "bullets": []}],
    })
    profile = parser.extract_profile(RESUME).profile
    assert profile.skills == ["Django"]
    assert profile.projects[0].skills == ["Django"]


def test_analysis_does_not_credit_a_negated_skill():
    llm.set_mock_response(ResumeProfile, {"skills": ["Django", "React", "Docker"]})
    index = retriever.JobIndex(embed=fake_embed)
    index.add([Job(job_id="fe", title="Frontend Developer", company="Co", description="React and Django",
                   required_skills=[RequiredSkill(skill="React", importance="high"),
                                    RequiredSkill(skill="Django", importance="high")])])
    result = analyzer.analyze(RESUME, index=index)
    assert "React" not in result.resume_skills and "Docker" not in result.resume_skills
    match = result.matches[0]
    assert match.matched_skills == ["Django"] and [m.skill for m in match.missing_skills] == ["React"]
    assert match.score == 50


def test_retrieval_does_not_embed_or_match_negated_phrases():
    seen: list[str] = []

    def recording(texts):
        seen.extend(texts)
        return fake_embed(texts)

    index = retriever.JobIndex(embed=recording)
    index.add([Job(job_id="a", title="Vue Developer", company="Co", description="Vue and CSS")])
    seen.clear()
    for method in (retriever.EMBEDDING, retriever.HYBRID):
        index.search("No experience with React, but built apps in Vue", method=method)
    assert seen and not any("React" in text for text in seen)
    assert set(skills.match_skills(retriever.resume_query("No experience with React, Vue"))) == set()
    # {Vue} against {Vue, CSS} is 1/sqrt(2); counting React too would give 1/sqrt(4).
    assert index.keyword_scores("No experience with React, but built apps in Vue")["a"] == pytest.approx(2 ** -0.5)
