"""Pydantic v2 models. The match models mirror the shape of mock_data.json."""
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Importance = Literal["high", "medium", "low"]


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
    fallback_reason: str | None = None  # why the LLM was not used; never contains resume text


class Job(BaseModel):
    """A job posting as stored in the index."""

    model_config = ConfigDict(str_strip_whitespace=True)

    job_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    company: str
    description: str = Field(min_length=1)
    location: str = ""


class RetrievedJob(BaseModel):
    job: Job
    similarity: float  # cosine similarity of the best-matching passages, -1 to 1 (not the 0-100 score)


class MissingSkill(BaseModel):
    skill: str
    importance: Importance
    suggestion: str


class BulletSuggestion(BaseModel):
    original: str
    suggested: str  # may only reword `original`, never add experience
    reason: str


class DiffPair(BaseModel):
    resume: str
    jd: str


class Diff(BaseModel):
    matched: list[DiffPair] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)


class JobMatch(BaseModel):
    job_id: str
    title: str
    company: str
    score: int = Field(ge=0, le=100)
    matched_skills: list[str] = Field(default_factory=list)
    missing_skills: list[MissingSkill] = Field(default_factory=list)
    bullets: list[BulletSuggestion] = Field(default_factory=list)
    jd_text: str = ""
    diff: Diff = Field(default_factory=Diff)


class AnalysisResult(BaseModel):
    """Top-level API payload, same as mock_data.json."""

    resume_skills: list[str] = Field(default_factory=list)
    resume_text: str = ""
    matches: list[JobMatch] = Field(default_factory=list)
