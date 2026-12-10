"""Manual check: parse a resume file and print the extracted skills.

    python backend/scripts/try_parser.py path/to/resume.pdf

Uses whatever LLM_PROVIDER is set in .env (mock has no canned response, so it
falls back to the keyword matcher). Prints skills and counts only, never the
resume text. Reads the file into memory and writes nothing to disk.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend import config, parser  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python backend/scripts/try_parser.py <resume.pdf|.docx|.txt>")
        return 2
    # Skill names may hold characters a redirected Windows console cannot encode.
    sys.stdout.reconfigure(errors="replace")
    path = Path(argv[1])
    try:
        with path.open("rb") as f:
            data = f.read(parser.MAX_BYTES + 1)  # enough for the size check, never more
        text = parser.extract_text(data, path.name)
    except OSError:
        print(f"Could not read {path}")
        return 1
    except parser.ParseError as e:
        print(f"Parse error: {e}")
        return 1

    result = parser.extract_profile(text)
    p = result.profile
    print(f"provider: {config.LLM_PROVIDER}   method: {result.method}"
          + ("  (keyword fallback)" if result.method == "taxonomy" else ""))
    if result.fallback_reason:
        print(f"LLM not used because: {result.fallback_reason}")
    print(f"characters parsed: {len(text)}   projects: {len(p.projects)}   experience entries: {len(p.experience)}")
    print(f"skills ({len(p.skills)}):")
    for s in p.skills:
        print(f"  - {s}{' (learning/basic: counts half)' if s in result.learning else ''}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
