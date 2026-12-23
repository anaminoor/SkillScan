# Labeling guide

`labels.json` says, for each resume in `resumes/`, which of the 46 jobs in
`backend/data/jobs.json` it fits. Base labels on the resume and the job text only,
never on what SkillScan returns.

| Label | Meaning |
|---|---|
| **2** strong fit | The resume shows the role's core work (the thing in the title and first requirement) **and** about three quarters or more of the listed Requirements. |
| **1** partial fit | Any one of: **(a)** the same kind of work in a different stack or subfield (React developer for an Angular role, NLP engineer for a vision role); **(b)** more than half the Requirements met, at least one of them specific to the role; **(c)** a project that does the role's core work, with several Requirements missing. |
| **0** (leave it out) | Anything else. General tools (Git, Linux, SQL, REST APIs, unit testing, communication) on their own never make a 1. |

## How to count a requirement

- Only the **Requirements** section counts. "Nice to have" can break a tie between 1 and 2, nothing more.
- A skill in a skills list counts, even with no project behind it.
- A hedged skill ("learning", "familiar with", "basic", "exploring") counts as about half.
- "No experience with X" counts as not having X.
- A bullet such as "Docker and CI/CD" counts as half when only one of the two is shown.

## Seniority

- For students, ignore the years a posting asks for. SkillScan is a skill-gap tool, so a student
  aiming at a 2-to-4-year role is a fair match.
- For someone with professional experience, an internship (or an entry-level role, if they have
  more than 2 years) is **at most a 1**.
- The generic Software Engineering Intern (j_046) is a 2 for generalist CS students, a 1 for other
  students who meet its language requirement, and 0 for working professionals.

## Unsure labels

`unsure` holds a note for each borderline call, including some jobs I left at 0. Review those first.
Every resume needs at least one 2, because MRR is the rank of the first strong match.

## Review and run

1. Edit `labels.json`: change, add or remove entries under `labels`. Delete an `unsure` note once
   you have decided.
2. Check the file:
   `.venv/Scripts/python.exe -m pytest -q backend/tests/test_eval.py`
3. Run the evaluation (fully offline; it needs the index from `backend/scripts/seed_jobs.py`):
   `.venv/Scripts/python.exe eval/run_eval.py`
   Add `--show-top 5` to see each resume's top five jobs from both rankers with their labels.
