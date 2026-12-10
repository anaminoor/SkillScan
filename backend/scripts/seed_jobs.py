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
from backend.schemas import Job  # noqa: E402

MAX_REQUEST_FAILURES = 3  # in a row, before giving up on the LLM for the rest of the run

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


def add_skills(jobs: list[Job], use_llm: bool = True, delay: float = 0) -> None:
    """Fill in each job's required_skills and report how they were obtained."""
    by_llm, failures, reported = 0, 0, False
    for number, job in enumerate(jobs, 1):
        calling = use_llm and failures < MAX_REQUEST_FAILURES
        if calling and delay and number > 1:
            time.sleep(delay)
        result = job_skills.extract(job.title, job.description, use_llm=calling)
        job.required_skills = result.skills
        if calling:
            failures = failures + 1 if result.request_failed else 0
            if result.fallback_reason and not reported:
                # Includes the provider's own message (API keys removed), e.g. "API key not valid".
                print(f"First LLM problem (job {number} of {len(jobs)}): {result.fallback_reason}")
                reported = True
        by_llm += result.method == "llm"
        if use_llm and number % 25 == 0:
            print(f"  skills: {number}/{len(jobs)} jobs")

    print(f"Required skills: {by_llm} jobs by the LLM ({config.LLM_PROVIDER}), "
          f"{len(jobs) - by_llm} by keyword fallback.")
    if failures >= MAX_REQUEST_FAILURES:
        print(f"Stopped calling the LLM after {MAX_REQUEST_FAILURES} failed requests in a row.")
    empty = sum(not job.required_skills for job in jobs)
    if empty:
        print(f"{empty} jobs list no recognisable skills; they will not be scored.")


def main(argv: list[str] | None = None) -> int:
    args = argparse.ArgumentParser(description="Load job descriptions into the ChromaDB index.")
    args.add_argument("--source", type=Path, default=DEFAULT_SOURCE, help="JSON list or CSV file")
    args.add_argument("--map", action="append", default=[], metavar="FIELD=COLUMN", help="repeatable")
    args.add_argument("--limit", type=int, help="load at most this many jobs")
    args.add_argument("--append", action="store_true", help="keep jobs already in the index")
    args.add_argument("--no-llm", action="store_true", help="extract skills by keyword only")
    args.add_argument("--delay", type=float, default=0, metavar="SECONDS", help="pause between LLM calls")
    opts = args.parse_args(argv)

    try:
        # Read everything before touching the index, so a bad file leaves it intact.
        jobs, skipped = load_jobs(opts.source, parse_mapping(opts.map), opts.limit)
        add_skills(jobs, use_llm=not opts.no_llm, delay=opts.delay)
        index = retriever.JobIndex()
        if not opts.append:
            index.reset()
        added = index.add(jobs)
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
