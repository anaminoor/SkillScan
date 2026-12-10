"""Load job descriptions into the ChromaDB index.

    python backend/scripts/seed_jobs.py                       # the bundled sample jobs

Any JSON list or CSV file works (for example a Kaggle dataset): map its columns.

    python backend/scripts/seed_jobs.py --source postings.csv ^
        --map "title=Job Title" --map company=Company --map "description=Job Description" --limit 500

Fields: title and description are required; company, location and job_id are optional.
The index is rebuilt each run unless --append is given.
"""
import argparse
import csv
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

from backend import retriever  # noqa: E402
from backend.schemas import Job  # noqa: E402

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


def main(argv: list[str] | None = None) -> int:
    args = argparse.ArgumentParser(description="Load job descriptions into the ChromaDB index.")
    args.add_argument("--source", type=Path, default=DEFAULT_SOURCE, help="JSON list or CSV file")
    args.add_argument("--map", action="append", default=[], metavar="FIELD=COLUMN", help="repeatable")
    args.add_argument("--limit", type=int, help="load at most this many jobs")
    args.add_argument("--append", action="store_true", help="keep jobs already in the index")
    opts = args.parse_args(argv)

    try:
        # Read everything before touching the index, so a bad file leaves it intact.
        jobs, skipped = load_jobs(opts.source, parse_mapping(opts.map), opts.limit)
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
