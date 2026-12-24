"""Load job descriptions into the ChromaDB index.

    python backend/scripts/seed_jobs.py                       # the bundled sample jobs

Any JSON list or CSV file works (for example a Kaggle dataset): map its columns.

    python backend/scripts/seed_jobs.py --source postings.csv ^
        --map "title=Job Title" --map company=Company --map "description=Job Description" --limit 500

Fields: title and description are required; company, location and job_id are optional.
The index is rebuilt each run unless --append is given.

Each job's required skills are extracted here and stored with it, one LLM call per
job (LLM_PROVIDER in .env). Jobs the LLM cannot read use the keyword fallback.
Use --no-llm to skip the LLM, or --delay to stay under a rate limit.

A run asks the LLM only about jobs it has not done yet with the same provider and
model, so after a run where the LLM was busy, run it again to finish the skipped
jobs. --fresh asks about every job again.

The skills stored in the index can be saved to a file and the index rebuilt from it
with no LLM at all (as the Docker build does), giving the same skills:

    python backend/scripts/seed_jobs.py --export-skills backend/data/indexed_skills.json
    python backend/scripts/seed_jobs.py --skills-from backend/data/indexed_skills.json

A job whose title or description changed since the export gets keyword skills.
"""
import argparse
import csv
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend import config, job_skills, retriever  # noqa: E402
from backend.schemas import Job, RequiredSkill  # noqa: E402

MAX_REQUEST_FAILURES = 3  # in a row, failures waiting cannot fix (a bad key): stop calling the LLM this run
MAX_BUSY_JOBS = 3  # in a row, jobs skipped because the LLM stayed busy: skip the rest of this run too
PROGRESS_EVERY = 25  # jobs between progress lines, while the LLM is being asked

DEFAULT_SOURCE = ROOT / "backend" / "data" / "jobs.json"
FIELDS = ("job_id", "title", "company", "description", "location")


def read_rows(source: Path) -> list[dict]:
    if source.suffix.lower() == ".json":
        rows = json.loads(source.read_text(encoding="utf-8-sig"))
        if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
            raise ValueError("A JSON source must be a list of objects.")
        return rows
    if source.suffix.lower() == ".csv":
        csv.field_size_limit(10_000_000)  # long descriptions exceed the default
        with source.open(encoding="utf-8-sig", errors="replace", newline="") as f:
            return list(csv.DictReader(f))
    raise ValueError("The source must be a .json or .csv file.")


def to_job(row: dict, mapping: dict[str, str]) -> Job | None:
    """One row as a Job, or None if it has no title or description."""

    def value(field: str) -> str:
        text = str(row.get(mapping.get(field, field)) or "")
        return text.replace("\r\n", "\n").replace("\r", "\n").strip()  # CSVs made on Windows keep CRLF

    title, description = value("title"), value("description")
    if not title or not description:
        return None
    company = value("company") or "Unknown company"
    # Without an id column, hash the content so re-running replaces rather than duplicates.
    job_id = value("job_id") or "j_" + hashlib.sha1(f"{title}\0{company}\0{description}".encode()).hexdigest()[:12]
    return Job(job_id=job_id, title=title, company=company, description=description, location=value("location"))


def load_jobs(source: Path, mapping: dict[str, str] | None = None, limit: int | None = None) -> tuple[list[Job], int]:
    """(jobs, number of rows skipped). Raises ValueError for an unusable source or mapping."""
    mapping = mapping or {}
    rows = read_rows(source)
    columns = {key for row in rows for key in row if key is not None}
    missing = [column for column in mapping.values() if column not in columns]
    if missing:
        raise ValueError(f"No column named {', '.join(map(repr, missing))}. Columns: {', '.join(sorted(columns))}")

    jobs: dict[str, Job] = {}
    skipped = 0
    for row in rows:
        if limit is not None and len(jobs) >= limit:
            break
        job = to_job(row, mapping)
        if job is None or job.job_id in jobs:
            skipped += 1
        else:
            jobs[job.job_id] = job
    if not jobs:
        raise ValueError(f"No usable rows. Map columns with --map. Columns: {', '.join(sorted(columns))}")
    return list(jobs.values()), skipped


def parse_mapping(pairs: list[str]) -> dict[str, str]:
    mapping = {}
    for pair in pairs:
        field, separator, column = pair.partition("=")
        if not separator or field not in FIELDS or not column:
            raise ValueError(f"--map expects field=column with field one of: {', '.join(FIELDS)}")
        mapping[field] = column
    return mapping


def add_skills(jobs: list[Job], use_llm: bool = True, delay: float = 0,
               done: dict[str, list[RequiredSkill]] | None = None) -> dict[str, str]:
    """Fill in each job's required_skills and report how they were obtained.

    `done` holds skills the LLM extracted in earlier runs, by request key (JobIndex.stored_skills):
    those jobs are not asked again. Returns {job_id: request key} for every job whose skills came
    from the LLM; the others get keyword skills, and the next run asks the LLM about them again.

    A job is skipped (keyword skills for now) if the LLM stays busy after llm.py's retries. That
    does not count towards MAX_REQUEST_FAILURES, which is for failures waiting cannot fix.
    """
    done = done or {}
    keys: dict[str, str] = {}
    by_llm = reused = calls = 0
    failures = busy = 0  # in a row
    skipped = untried = 0  # jobs left for the next run: the LLM was busy, or it was not asked
    reported = False
    for number, job in enumerate(jobs, 1):
        if calls and number > 1 and (number - 1) % PROGRESS_EVERY == 0:
            print(f"  ...{number - 1} of {len(jobs)} jobs processed so far")
        key = job_skills.request_key(job.title, job.description) if use_llm else None
        if key in done:
            job.required_skills, keys[job.job_id] = done[key], key
            reused += 1
            continue
        calling = use_llm and failures < MAX_REQUEST_FAILURES and busy < MAX_BUSY_JOBS
        if calling and delay and calls:
            time.sleep(delay)
        result = job_skills.extract(job.title, job.description, use_llm=calling)
        calls += calling
        job.required_skills = result.skills
        if result.method == "llm":
            keys[job.job_id] = key
            by_llm += 1
            failures = busy = 0
        elif calling and result.transient:
            busy += 1
            skipped += 1
            print(f"Skipped job {number} of {len(jobs)} ({job.title}) for now: {result.fallback_reason}")
        elif calling:
            if result.request_failed:
                failures += 1
            else:
                failures = busy = 0  # the LLM answered, just not usefully
            if not reported:
                # Includes the provider's own message (API keys removed), e.g. "API key not valid".
                print(f"First LLM problem (job {number} of {len(jobs)}): {result.fallback_reason}")
                reported = True
        elif use_llm and busy >= MAX_BUSY_JOBS:
            untried += 1

    fallback = len(jobs) - by_llm - reused
    earlier = f"{reused} done in an earlier run, " if reused else ""
    print(f"Required skills: {by_llm} jobs by the LLM ({config.LLM_PROVIDER}), {earlier}"
          f"{fallback} by keyword fallback.")
    if failures >= MAX_REQUEST_FAILURES:
        print(f"Stopped calling the LLM after {MAX_REQUEST_FAILURES} failed requests in a row.")
    if untried:
        print(f"Stopped calling the LLM after it stayed busy for {MAX_BUSY_JOBS} jobs in a row; "
              f"skipped the remaining {untried} jobs too.")
    if skipped + untried:
        print(f"{skipped + untried} jobs were skipped because the LLM was busy; they use keyword skills for now.")
    if use_llm and fallback:
        print("Run the same command again later to finish: it asks the LLM only about jobs "
              "without LLM skills, and keeps the rest.")
    empty = sum(not job.required_skills for job in jobs)
    if empty:
        print(f"{empty} jobs list no recognisable skills; they will not be scored.")
    return keys


def posting_hash(job: Job) -> str:
    """Identifies a posting's text, so saved skills are used only for the posting they came from."""
    return hashlib.sha256(f"{job.title}\0{job.description}".encode()).hexdigest()[:16]


def export_skills(index: retriever.JobIndex, path: Path) -> int:
    """Save every indexed job's stored skills (and the key of the LLM request they came from) to
    `path`, by job_id. Returns how many jobs were saved."""
    keys = index.skills_keys()
    saved = {job.job_id: {"posting": posting_hash(job), "skills_key": keys.get(job.job_id, ""),
                          "required_skills": [s.model_dump() for s in job.required_skills]}
             for job in index.all_jobs()}
    path.write_text(json.dumps(saved, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return len(saved)


def apply_saved_skills(jobs: list[Job], saved: dict) -> tuple[dict[str, str], int]:
    """Give each job the skills saved for its posting (export_skills); a job with none saved, or
    whose text changed since, gets keyword skills. Returns ({job_id: skills key}, jobs that
    used saved skills). Asks no LLM."""
    keys: dict[str, str] = {}
    used = 0
    for job in jobs:
        entry = saved.get(job.job_id)
        if entry and entry.get("posting") == posting_hash(job):
            job.required_skills = [RequiredSkill(**s) for s in entry["required_skills"]]
            if entry.get("skills_key"):
                keys[job.job_id] = entry["skills_key"]
            used += 1
        else:
            job.required_skills = job_skills.extract(job.title, job.description, use_llm=False).skills
    return keys, used


def main(argv: list[str] | None = None) -> int:
    args = argparse.ArgumentParser(description="Load job descriptions into the ChromaDB index.")
    args.add_argument("--source", type=Path, default=DEFAULT_SOURCE, help="JSON list or CSV file")
    args.add_argument("--map", action="append", default=[], metavar="FIELD=COLUMN", help="repeatable")
    args.add_argument("--limit", type=int, help="load at most this many jobs")
    args.add_argument("--append", action="store_true", help="keep jobs already in the index")
    args.add_argument("--no-llm", action="store_true", help="extract skills by keyword only")
    args.add_argument("--fresh", action="store_true", help="ask the LLM about every job, even ones done before")
    args.add_argument("--delay", type=float, default=0, metavar="SECONDS", help="pause between LLM calls")
    args.add_argument("--export-skills", type=Path, metavar="FILE", help="save the index's stored skills and stop")
    args.add_argument("--skills-from", type=Path, metavar="FILE", help="use skills saved by --export-skills; no LLM")
    opts = args.parse_args(argv)

    if opts.export_skills:
        try:
            saved = export_skills(retriever.JobIndex(), opts.export_skills)
        except (OSError, retriever.IndexMismatch) as e:
            print(f"Could not export the skills: {type(e).__name__}")
            return 1
        print(f"Saved the stored skills of {saved} jobs to {opts.export_skills}.")
        return 0

    try:
        # Read everything before touching the index, so a bad file leaves it intact.
        jobs, skipped = load_jobs(opts.source, parse_mapping(opts.map), opts.limit)
        index = retriever.JobIndex()
        if opts.skills_from:
            saved = json.loads(opts.skills_from.read_text(encoding="utf-8"))
            keys, used = apply_saved_skills(jobs, saved)
            print(f"Required skills: {used} jobs from {opts.skills_from.name}, {len(jobs) - used} by keyword "
                  f"(not in it, or their text changed).")
        else:
            done = {} if opts.fresh or opts.no_llm else index.stored_skills()
            keys = add_skills(jobs, use_llm=not opts.no_llm, delay=opts.delay, done=done)
        if not opts.append:
            index.reset()
        added = index.add(jobs, skills_keys=keys)
    except OSError:
        print(f"Could not read {opts.source} or write the index.")
        return 1
    except (ValueError, retriever.IndexMismatch) as e:
        print(f"Error: {e}")
        return 1
    print(f"Indexed {added} jobs ({skipped} rows skipped). The index now holds {index.count()} jobs.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
