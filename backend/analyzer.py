"""Skill-gap analysis: resume text in, ranked and explained job matches out.

Retrieval (embeddings fused with keyword overlap) only picks which jobs to analyse. The score is the weighted
share of a job's required skills that the resume has, computed here with no LLM:
high=3, medium=2, low=1; a skill the resume has counts in full. Half credit goes
to a related skill, or to one the resume only says is being learned or is basic.

Privacy: the resume text stays in memory. It is returned to the caller for the
diff view and is never written or logged.
"""
from collections.abc import Callable, Iterable
from dataclasses import dataclass

from backend import job_skills, llm, parser, proficiency, retriever, rewriter, skills
from backend.schemas import (
    WEIGHTS,
    AnalysisResult,
    Diff,
    DiffPair,
    Job,
    JobMatch,
    MissingSkill,
    Notice,
    PartialSkill,
    RequiredSkill,
    ResumeProfile,
)

CANDIDATE_JOBS = 10


def skills_by_keyword(rate_limited: bool = False) -> Notice:
    """The notice for skills found by keyword, naming the provider in use and why it was not."""
    who = llm.provider_label() or "The AI"
    why = "hit its rate limit" if rate_limited else "could not be used"
    later = " Try again in a minute." if rate_limited else ""
    return Notice(code="skills_by_keyword", message=f"{who} {why}, so your skills were found by keyword matching.{later}")


def rewrites_unavailable(rate_limited: bool = False) -> Notice:
    who = llm.provider_label() or "The AI"
    why = "hit its rate limit" if rate_limited else "could not reword your bullets right now"
    later = " Try again in a minute." if rate_limited else ""
    return Notice(code="rewrites_unavailable", message=f"{who} {why}, so your bullets are shown as written.{later}")


@dataclass
class SkillScore:
    score: int  # 0-100
    matched: list[str]
    partial: list[PartialSkill]
    missing: list[RequiredSkill]  # most important first


def score_skills(required: list[RequiredSkill], have: list[str], learning: list[str] = ()) -> SkillScore:
    """Compare a job's required skills (at least one) with the resume's skills.

    `learning` are the skills in `have` that count half. They earn no related credit.
    """
    studying = {s.casefold() for s in skills.normalize_skills(list(learning))}
    mine = [s for s in skills.normalize_skills(have) if s.casefold() not in studying]
    owned = {s.casefold() for s in mine}
    matched, partial, missing = [], [], []
    halves = total = 0  # integers, so that 62.5 rounds up to 63 without float surprises
    for item in required:
        weight = WEIGHTS[item.importance]
        total += weight
        if item.skill.casefold() in owned:
            matched.append(item.skill)
            halves += 2 * weight
            continue
        if item.skill.casefold() in studying:
            via, basis = item.skill, "learning"
        else:
            via, basis = next((s for s in mine if item.skill in skills.related_to(s)), None), "related"
        if via:
            partial.append(PartialSkill(skill=item.skill, importance=item.importance, via=via, basis=basis))
            halves += weight
        else:
            missing.append(item)
    missing.sort(key=lambda m: -WEIGHTS[m.importance])
    return SkillScore((100 * halves + total) // (2 * total), matched, partial, missing)


def resume_skills(text: str, profile: ResumeProfile) -> list[str]:
    """Skills the resume actually states: what the model extracted, if it is there, plus keyword hits."""
    claimed = [*profile.skills]
    for item in [*profile.projects, *profile.experience]:
        claimed += item.skills
    stated = [s for s in claimed if skills.find_mention(text, s)]  # drop anything the model inferred
    return skills.normalize_skills(stated + skills.match_skills(text))


def _diff(resume_text: str, jd_text: str, result: SkillScore) -> Diff:
    """Phrases to highlight. A skill is left out when its words are not literally there."""

    def pairs(items: list[tuple[str, str]]) -> list[DiffPair]:
        found = ((skills.find_mention(resume_text, mine), skills.find_mention(jd_text, theirs))
                 for mine, theirs in items)
        return [DiffPair(resume=r, jd=j) for r, j in found if r and j]

    return Diff(
        matched=pairs([(s, s) for s in result.matched]),
        partial=pairs([(p.via, p.skill) for p in result.partial]),
        missing=[j for m in result.missing if (j := skills.find_mention(jd_text, m.skill))],
    )


def _required(job: Job) -> list[RequiredSkill]:
    return job.required_skills or job_skills.from_keywords(job.title, job.description)


def _bullet_weights(required: list[RequiredSkill], result: SkillScore) -> dict[str, int]:
    """The job's skills a bullet can show, by importance: those the resume has, and for a
    half-credit skill both it and the resume skill that earns the credit."""
    importance = {r.skill: WEIGHTS[r.importance] for r in required}
    weights = {s: importance[s] for s in result.matched}
    for p in result.partial:
        for name in (p.skill, p.via):
            weights[name] = max(weights.get(name, 0), WEIGHTS[p.importance])
    return weights


def _similarities(index: retriever.JobIndex, bullets: list[str],
                  jobs: list[tuple[Job, list[RequiredSkill]]]) -> list[dict[str, float]]:
    """For each job, the cosine similarity of each bullet to its title and required skills."""
    if not bullets or not jobs:
        return [{} for _ in jobs]
    queries = [f"{job.title}: {', '.join(r.skill for r in required)}" for job, required in jobs]
    vectors = index.embed(queries + bullets)  # unit vectors, made locally
    return [{b: sum(x * y for x, y in zip(query, vector)) for b, vector in zip(bullets, vectors[len(queries):])}
            for query in vectors[:len(queries)]]


def score_jobs(text: str, have: list[str], jobs: Iterable[Job]
               ) -> tuple[list[str], list[str], list[tuple[Job, list[RequiredSkill], SkillScore]]]:
    """Score each job against the resume's skills and sort by score; ties keep the given order.

    `text` is the resume with negated phrases blanked (proficiency.without_negated). Returns the
    resume's skills (plus any a job names outside the taxonomy that the text states), the ones
    that count half, and the (job, required skills, score) triples, best first.
    """
    candidates = [(job, required) for job in jobs if (required := _required(job))]
    # A job may ask for a skill the taxonomy does not know; look for it in the resume by name.
    have = skills.normalize_skills(have + [
        r.skill for _, required in candidates for r in required
        if not skills.is_known(r.skill) and skills.find_mention(text, r.skill)
    ])
    learning = proficiency.learning_skills(text, have)
    scored = [(job, required, score_skills(required, have, learning)) for job, required in candidates]
    scored.sort(key=lambda item: -item[2].score)  # stable: ties keep the retrieval order
    return have, learning, scored


def analyze(resume_text: str, index: retriever.JobIndex | None = None, k: int = CANDIDATE_JOBS,
            progress: Callable[[str], None] | None = None, extra_jobs: Iterable[Job] = ()) -> AnalysisResult:
    """Analyse the k jobs nearest to the resume, plus any `extra_jobs` (such as a pasted job
    description), and rank them by skill score. `extra_jobs` is read only once the resume's
    skills are known, so it may be a generator still waiting for a job's skills.

    Without a working LLM the scores are unchanged in method; skills come from the
    keyword fallback, bullets are returned as written, and notices say so. `progress` is
    told each step in words that hold counts only, never resume text, with the step's stage
    and its count for clients that draw the progress: progress(message, stage, count).
    """
    step = progress or (lambda *_: None)
    stated = proficiency.without_negated(resume_text)  # "no experience with React" claims nothing
    extraction = parser.extract_profile(resume_text)
    profile = extraction.profile
    have = resume_skills(stated, profile)
    by_keyword = " (by keyword: the AI was unavailable)" if extraction.method == "taxonomy" else ""
    step(f"extracting skills... {len(have)} found{by_keyword}", "skills", len(have))

    index = index or retriever.JobIndex()
    jobs_indexed = index.count()
    step(f"scanning {jobs_indexed} jobs...", "jobs", jobs_indexed)
    jobs = [*extra_jobs, *(r.job for r in index.search(resume_text, k=k))]  # similarity is used for nothing else
    have, learning, scored = score_jobs(stated, have, jobs)
    step(f"analyzing top {len(scored)}...", "analyze", len(scored))

    headings = rewriter.bullet_headings(resume_text, profile)
    bullets = list(headings)
    similar = _similarities(index, bullets, [(job, required) for job, required, _ in scored])
    contexts = []
    if bullets and scored:
        step("rewriting bullets...", "rewrite")
    for (job, required, result), similarity in zip(scored, similar):
        covered = result.matched + [p.via for p in result.partial]
        contexts.append(rewriter.JobContext(
            job_id=job.job_id,
            title=job.title,
            skills=list(dict.fromkeys(covered)),
            bullets=rewriter.relevant_bullets(bullets, _bullet_weights(required, result), headings, similarity),
            missing=[m.skill for m in result.missing],
        ))
    suggestions, tips = rewriter.advise(contexts, headings)

    matches = []
    for job, required, result in scored:
        jd_text = f"{job.title} - {job.company}\n\n{job.description}"
        matches.append(JobMatch(
            job_id=job.job_id,
            title=job.title,
            company=job.company,
            score=result.score,
            required_skills=required,
            matched_skills=result.matched,
            partial_skills=result.partial,
            missing_skills=[
                MissingSkill(skill=m.skill, importance=m.importance, suggestion=tips[m.skill])
                for m in result.missing
            ],
            critical_gaps=[m.skill for m in result.missing if m.importance == "high"],
            bullets=suggestions[job.job_id],
            jd_text=jd_text,
            diff=_diff(resume_text, jd_text, result),
        ))
    notices = [skills_by_keyword(extraction.rate_limited)] if extraction.method == "taxonomy" else []
    reasons = {b.reason for m in matches for b in m.bullets}
    if reasons & {rewriter.UNAVAILABLE_REASON, rewriter.RATE_LIMITED_REASON}:
        notices.append(rewrites_unavailable(rewriter.RATE_LIMITED_REASON in reasons))
    return AnalysisResult(resume_skills=have, learning_skills=learning, resume_text=resume_text, matches=matches,
                          notices=notices)
