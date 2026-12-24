"""Manual check: run the whole analysis on a resume file.

    python backend/scripts/try_analyzer.py path/to/resume.pdf

With LLM_PROVIDER=groq, claude or gemini, resume text is sent to that provider. Prints
scores and skill names only, never the resume text or its bullets. Build the
index first with seed_jobs.py.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from backend import analyzer, config, parser, retriever, rewriter  # noqa: E402


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print("usage: python backend/scripts/try_analyzer.py <resume.pdf|.docx|.txt>")
        return 2
    sys.stdout.reconfigure(errors="replace")
    path = Path(argv[1])
    try:
        with path.open("rb") as f:
            data = f.read(parser.MAX_BYTES + 1)
        result = analyzer.analyze(parser.extract_text(data, path.name))
    except OSError:
        print(f"Could not read {path}")
        return 1
    except (parser.ParseError, retriever.IndexMismatch) as e:
        print(f"Error: {e}")
        return 1
    if not result.matches:
        print("No jobs to score. Run: python backend/scripts/seed_jobs.py")
        return 1

    print(f"LLM provider: {config.LLM_PROVIDER}")
    marked = [f"{s} (learning/basic)" if s in result.learning_skills else s for s in result.resume_skills]
    print(f"Skills found: {', '.join(marked) or 'none'}")
    for rank, m in enumerate(result.matches, 1):
        print(f"\n#{rank:02d}  {m.score:3d}  {m.title} - {m.company}")
        print(f"     matched: {', '.join(m.matched_skills) or '-'}")
        partial = [f"{p.skill} ({'learning' if p.basis == 'learning' else 'via ' + p.via})" for p in m.partial_skills]
        print(f"     partial: {', '.join(partial) or '-'}")
        print(f"     missing: {', '.join(f'{g.skill} [{g.importance}]' for g in m.missing_skills) or '-'}")
        count = {status: sum(b.status == status for b in m.bullets) for status in ("reworded", "relevant", "kept")}
        print(f"     bullets: {count['reworded']} reworded, {count['relevant']} already relevant, "
              f"{count['kept']} kept as written")
    if any(b.reason == rewriter.UNAVAILABLE_REASON for m in result.matches for b in m.bullets):
        print("\nThe LLM could not be reached, so no bullets were reworded. Check LLM_PROVIDER, the key and rate limits.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
