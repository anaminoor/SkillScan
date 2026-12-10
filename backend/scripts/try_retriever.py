"""Manual check: rank the indexed jobs against a resume file.

    python backend/scripts/try_retriever.py path/to/resume.pdf

Runs entirely on your machine (no LLM call). Prints job titles and similarity
only, never the resume text. Build the index first with seed_jobs.py.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend import parser, retriever  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python backend/scripts/try_retriever.py <resume.pdf|.docx|.txt>")
        return 2
    sys.stdout.reconfigure(errors="replace")
    path = Path(argv[1])
    try:
        with path.open("rb") as f:
            data = f.read(parser.MAX_BYTES + 1)
        text = parser.extract_text(data, path.name)
        matches = retriever.JobIndex().search(text)
    except OSError:
        print(f"Could not read {path}")
        return 1
    except (parser.ParseError, retriever.IndexMismatch) as e:
        print(f"Error: {e}")
        return 1
    if not matches:
        print("The job index is empty. Run: python backend/scripts/seed_jobs.py")
        return 1
    for rank, m in enumerate(matches, 1):
        print(f"#{rank:02d}  {m.similarity:.3f}  {m.job.title} - {m.job.company} ({m.job.location})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
