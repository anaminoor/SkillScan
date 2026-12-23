# Labeling guide

`labels.json` says, for each resume in `resumes/`, which of the 46 jobs in
`backend/data/jobs.json` it fits. Base labels on the resume and the job text only,
never on what SkillScan returns.

| Label | Meaning |
|---|---|
| **2** strong fit | The resume shows the role's core work **and** about three quarters or more of the listed Requirements. |
| **1** partial fit | Any one of: **(a)** the same kind of work in a different stack or subfield (React developer for an Angular role, NLP engineer for a vision role); **(b)** more than half the Requirements met, at least one of them specific to the role; **(c)** a project that does the role's core work, with several Requirements missing. |
| **0** (leave it out) | Anything else. General requirements on their own never make a 1. |

## Terms

- **Core work** is the work the title and Responsibilities describe, read narrowly. For j_002
  Machine Learning Engineer it is forecasting with gradient-boosted models, not ML in general.
- **Same kind of work** (rule a) has two limits. Browser-side work and mainly server-side work
  (PHP, Rails, Django) are not the same kind. Server-side API services and server-rendered web
  apps (Django, Rails, PHP) are not the same kind either. React web work and React Native work
  are the same kind (one component model on another platform, like Android to iOS), but only when
  the resume shows React itself, not just JavaScript.
- **General requirements**: Git, Linux, SQL, REST APIs, unit testing, communication, Docker,
  CI/CD, Agile and state management.
- **Specific to the role** (rule b): a requirement from the role's own stack or domain, at least
  half met. General-purpose languages and runtimes (Python, JavaScript/TypeScript, Java, Node.js)
  are not role-specific on their own; a bullet such as "Python and FastAPI" is role-specific only
  through the part that is not the language.

## How to count a requirement

- Only the **Requirements** section counts. "Nice to have" can break a tie between 1 and 2, nothing more.
- Labels use only what the resume states. Nothing is implied by a degree, a job title or a
  course name (a CS degree does not show data structures and algorithms).
- A skill in a skills list counts, even with no project behind it.
- Student projects count as evidence the same way across all jobs: a project that is enough for a
  label on one job is enough for the matching rule on every other job.
- A hedged skill ("learning", "familiar with", "basic", "exploring") counts as about half.
  A completed course counts in full.
- "No experience with X" counts as not having X.
- A bullet such as "Docker and CI/CD" counts as half when only one of the two is shown.

## Seniority

- For students, ignore the years a posting asks for. SkillScan is a skill-gap tool, so a student
  aiming at a 2-to-4-year role is a fair match.
- For someone with professional experience, an internship (or an entry-level role, if they have
  more than 2 years) is **at most a 1**.
- The generic Software Engineering Intern (j_046) is a 2 for any CS student who meets its language,
  data structures and Git requirements; a 1 for other students who meet its language requirement or
  use a closely related language (C# for Java, for example); and 0 for working professionals.

Every resume needs at least one 2, because MRR is the rank of the first strong match.

## Frozen labels

The labels were reviewed resume by resume and frozen on 2026-12-23, before any results were
read. After that, a label may change only to fix a clear factual error (for example, a skill
the resume does not state, or a misread job). Each fix is logged below with the date, resume,
job, old and new label, and the reason. Rule changes and judgment calls are not fixes.

### Corrections log

None yet.

## Run

1. Check the file: `.venv/Scripts/python.exe -m pytest -q backend/tests/test_eval.py`
2. Run the evaluation (fully offline; it needs the index from `backend/scripts/seed_jobs.py`):
   `.venv/Scripts/python.exe eval/run_eval.py`
   Add `--show-top 5` to see each resume's top five jobs from both rankers with their labels.
