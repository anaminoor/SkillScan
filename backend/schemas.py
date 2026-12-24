"""Pydantic v2 models. The match models mirror the shape of mock_data.json."""
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Importance = Literal["high", "medium", "low"]
WEIGHTS: dict[str, int] = {"high": 3, "medium": 2, "low": 1}  # used by the match score


class Project(BaseModel):
    name: str = ""
    bullets: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)


class Experience(BaseModel):
    title: str = ""
    company: str = ""
    bullets: list[str] = Field(default_factory=list)
    skills: list[str] = Field(default_factory=list)


class ResumeProfile(BaseModel):
    """What the LLM extracts from a resume. Only things the resume states."""

    # Required on purpose: otherwise "{}" or any wrong-shaped reply validates as an empty profile.
    skills: list[str]
    projects: list[Project] = Field(default_factory=list)
    experience: list[Experience] = Field(default_factory=list)


class ExtractionResult(BaseModel):
    profile: ResumeProfile
    method: Literal["llm", "taxonomy"]  # "taxonomy" = keyword fallback, no LLM output used
    learning: list[str] = Field(default_factory=list)  # skills only mentioned as being learned or basic
    fallback_reason: str | None = None  # why the LLM was not used; never contains resume text
    rate_limited: bool = False  # the LLM was not used because of the provider's rate limit


class RequiredSkill(BaseModel):
    skill: str
    importance: Importance

    @field_validator("importance", mode="before")
    @classmethod
    def _lower(cls, value):  # models sometimes answer "High"
        return value.strip().lower() if isinstance(value, str) else value


class JobSkills(BaseModel):
    """What the LLM returns for one job posting at seed time."""

    skills: list[RequiredSkill]  # required, so "{}" does not validate


class Job(BaseModel):
    """A job posting as stored in the index."""

    model_config = ConfigDict(str_strip_whitespace=True)

    job_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    company: str
    description: str = Field(min_length=1)
    location: str = ""
    required_skills: list[RequiredSkill] = Field(default_factory=list)  # extracted by seed_jobs.py


class RetrievedJob(BaseModel):
    job: Job
    similarity: float  # cosine similarity of the best-matching passages, -1 to 1 (not the 0-100 score)


class PartialSkill(BaseModel):
    skill: str  # what the job asks for
    importance: Importance
    via: str  # the resume skill that earns half credit: a related one, or this one if still being learned
    basis: Literal["related", "learning"] = "related"


class MissingSkill(BaseModel):
    skill: str
    importance: Importance
    suggestion: str


class BulletSuggestion(BaseModel):
    original: str
    suggested: str  # may only reword `original`, never add experience
    reason: str
    # original: not tailored yet (a scan never asks the LLM; POST /api/rewrite does). reworded:
    # `suggested` differs. relevant: nothing to change but a word or two, so it is shown as it is.
    # kept: no rewording passed the checks, or the LLM was unavailable.
    status: Literal["original", "reworded", "relevant", "kept"]
    project_skills: list[str] = Field(default_factory=list)  # skills on the bullet's own project heading


class BulletIn(BaseModel):
    """One bullet to tailor, as a scan returned it."""

    model_config = ConfigDict(extra="forbid")

    text: str = Field(min_length=1, max_length=400)
    project_skills: list[Annotated[str, Field(min_length=1, max_length=60)]] = Field(default_factory=list,
                                                                                     max_length=20)


class RewriteRequest(BaseModel):
    """POST /api/rewrite: one job and its 1-3 relevant bullets, never the whole resume."""

    model_config = ConfigDict(extra="forbid")

    job_id: str = Field(min_length=1, max_length=80)
    title: str = Field(min_length=1, max_length=200)
    skills: list[Annotated[str, Field(min_length=1, max_length=60)]] = Field(max_length=40)  # the job's, that the resume covers
    bullets: list[BulletIn] = Field(min_length=1, max_length=3)


class DiffPair(BaseModel):
    resume: str
    jd: str


class Diff(BaseModel):
    matched: list[DiffPair] = Field(default_factory=list)
    partial: list[DiffPair] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)


class JobMatch(BaseModel):
    job_id: str
    title: str
    company: str
    score: int = Field(ge=0, le=100)  # weighted share of required_skills the resume covers
    required_skills: list[RequiredSkill] = Field(default_factory=list)  # lets the score be checked
    matched_skills: list[str] = Field(default_factory=list)
    partial_skills: list[PartialSkill] = Field(default_factory=list)
    missing_skills: list[MissingSkill] = Field(default_factory=list)
    critical_gaps: list[str] = Field(default_factory=list)  # missing skills of high importance
    bullets: list[BulletSuggestion] = Field(default_factory=list)
    jd_text: str = ""
    diff: Diff = Field(default_factory=Diff)


class Notice(BaseModel):
    """Something the user should know about how a result was made, such as "bullet rewrites are
    unavailable right now". code is for clients; message is for people."""

    code: Literal["skills_by_keyword", "rewrites_unavailable", "fallback_model", "deadline"]
    message: str


class AnalysisResult(BaseModel):
    """Top-level API payload, same as mock_data.json."""

    resume_skills: list[str] = Field(default_factory=list)
    learning_skills: list[str] = Field(default_factory=list)  # those of resume_skills that count half
    resume_text: str = ""
    matches: list[JobMatch] = Field(default_factory=list)
    notices: list[Notice] = Field(default_factory=list)


class Rewrite(BaseModel):
    job_id: str
    bullet_id: int
    suggested: str


class GapTip(BaseModel):
    skill: str
    suggestion: str


class Advice(BaseModel):
    """What the LLM returns for the batched bullet-rewrite call."""

    rewrites: list[Rewrite]
    tips: list[GapTip]
