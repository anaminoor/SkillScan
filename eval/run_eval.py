"""Measure how well the retriever ranks jobs against labeled resumes.

    .venv/Scripts/python.exe eval/run_eval.py               # tables of metrics
    .venv/Scripts/python.exe eval/run_eval.py --show-top 5  # and each resume's top jobs
    .venv/Scripts/python.exe eval/run_eval.py --json eval/results/run.json

For each resume in eval/resumes/, every job in backend/data/jobs.json is ranked five ways:

  emb      JobIndex.search(), embeddings (local model, no LLM)
  kw       keyword overlap of taxonomy skills (retriever.keyword_overlap)
  hyb      JobIndex.search(method=HYBRID): reciprocal rank fusion of emb and kw
  fin_emb  the order users see today: emb's top 10, re-sorted by skill score (analyzer.score_jobs)
  fin_hyb  the same with hyb's top 10

All five read the resume with negated phrases blanked ("no experience with React").
The final orders use keyword skill extraction for the resume, as the app does when the
LLM is unavailable, so the run stays offline; job skills are those stored in the index.
Jobs past the top 10 follow in retrieval order. Results are scored against
eval/labels.json (see LABELING.md) and compared with eval/results/baseline.json.

Runs offline: no API key, no network. Needs the index built by backend/scripts/seed_jobs.py
and the embedding model in the local cache (seeding downloads it once).
"""
import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend import analyzer, config, parser, proficiency, retriever, skills  # noqa: E402
from backend.schemas import ResumeProfile  # noqa: E402
from backend.scripts import seed_jobs  # noqa: E402
from eval import metrics  # noqa: E402

EVAL_DIR = ROOT / "eval"
LABELS_PATH = EVAL_DIR / "labels.json"
RESUMES_DIR = EVAL_DIR / "resumes"
BASELINE_PATH = EVAL_DIR / "results" / "baseline.json"
K_NDCG = K_PRECISION = 5
K_RECALL = 10
WORST_N = 3
METRICS = ("ndcg5", "p5", "r10", "rr")
METRIC_NAMES = ("nDCG@5", "P@5", "R@10", "MRR")
METHODS = {
    "emb": "embeddings",
    "kw": "keywords",
    "hyb": "hybrid (RRF, k=60)",
    "fin_emb": "final: emb top 10 by skill score",
    "fin_hyb": "final: hyb top 10 by skill score",
}


class EvalError(Exception):
    """Inputs the eval cannot run on (bad labels, stale index, missing model)."""


# ---------------------------------------------------------------- inputs

def load_labels(path: Path = LABELS_PATH, resumes_dir: Path = RESUMES_DIR,
                job_ids: set[str] | None = None) -> dict[str, dict[str, int]]:
    """{resume file name: {job_id: 1 or 2}}. Raises EvalError listing every problem found."""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise EvalError(f"Could not read {path.name}: {e}") from None
    resumes = data.get("resumes") if isinstance(data, dict) else None
    if not isinstance(resumes, dict):
        raise EvalError(f'{path.name} needs a "resumes" object')
    if job_ids is None:
        job_ids = {job.job_id for job in load_jobs()}

    problems = []
    files = {p.name for p in resumes_dir.glob("*.txt")}
    problems += [f"{name}: no such file in {resumes_dir.name}/" for name in sorted(set(resumes) - files)]
    problems += [f"{name}: file has no labels" for name in sorted(files - set(resumes))]

    out: dict[str, dict[str, int]] = {}
    for name in sorted(resumes):
        entry = resumes[name]
        labels = entry.get("labels") if isinstance(entry, dict) else None
        unsure = entry.get("unsure", {}) if isinstance(entry, dict) else None
        if not isinstance(labels, dict) or not isinstance(unsure, dict):
            problems.append(f'{name}: needs a "labels" object (and optionally "unsure")')
            continue
        for job_id, label in sorted(labels.items()):
            if job_id not in job_ids:
                problems.append(f"{name}: unknown job {job_id}")
            if label not in (1, 2) or isinstance(label, bool):
                problems.append(f"{name}: {job_id} is {label!r}; use 2 or 1, or leave the job out for 0")
        for job_id, note in sorted(unsure.items()):
            if job_id not in job_ids:
                problems.append(f"{name}: unsure note for unknown job {job_id}")
            if not isinstance(note, str):
                problems.append(f"{name}: unsure note for {job_id} must be text")
        if metrics.STRONG not in labels.values():
            problems.append(f"{name}: needs at least one strong fit (2)")
        out[name] = labels
    if problems:
        raise EvalError("labels.json has problems:\n  " + "\n  ".join(problems))
    return out


def load_jobs():
    return seed_jobs.load_jobs(seed_jobs.DEFAULT_SOURCE)[0]


def read_resume(path: Path) -> str:
    """The text the app would get from this file upload."""
    return parser.extract_text(path.read_bytes(), path.name)


def load_baseline(path: Path = BASELINE_PATH) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


# ---------------------------------------------------------------- rankers

def search_ranking(index: retriever.JobIndex, resume_text: str, job_ids: list[str],
                   method: str = retriever.EMBEDDING) -> list[str]:
    """Every job, best first, as JobIndex.search() ranks them with `method`."""
    ranked = [r.job.job_id for r in index.search(resume_text, k=len(job_ids), method=method)]
    stale = sorted(set(ranked) - set(job_ids))
    if stale:
        raise EvalError(f"The index holds jobs not in jobs.json ({', '.join(stale[:5])}). "
                        "Rebuild it: python backend/scripts/seed_jobs.py")
    return ranked + sorted(set(job_ids) - set(ranked))  # any job search left out goes last


def keyword_ranking(resume_text: str, jobs) -> list[str]:
    """Keyword overlap of taxonomy skills (retriever.keyword_overlap), ties by job_id.

    Negated phrases are blanked first; a hedged mention ("learning Docker") still counts.
    """
    have = set(skills.match_skills(retriever.resume_query(resume_text)))
    score = {job.job_id: retriever.keyword_overlap(have, retriever.job_keywords(job)) for job in jobs}
    return sorted(score, key=lambda job_id: (-score[job_id], job_id))


def final_ranking(index: retriever.JobIndex, resume_text: str, retrieval: list[str], method: str) -> list[str]:
    """The order the app shows: the method's top jobs re-sorted by skill score, then the rest."""
    stated = proficiency.without_negated(resume_text)
    profile = ResumeProfile(skills=skills.match_skills(stated))  # the app's keyword fallback
    have = analyzer.resume_skills(stated, profile)
    retrieved = [r.job for r in index.search(resume_text, k=analyzer.CANDIDATE_JOBS, method=method)]
    _, _, scored = analyzer.score_jobs(stated, have, retrieved)
    shown = [job.job_id for job, _, _ in scored]
    return shown + [job_id for job_id in retrieval if job_id not in shown]


def rankings_for(index: retriever.JobIndex, text: str, jobs, job_ids: list[str]) -> dict[str, list[str]]:
    emb = search_ranking(index, text, job_ids, retriever.EMBEDDING)
    hyb = search_ranking(index, text, job_ids, retriever.HYBRID)
    return {
        "emb": emb,
        "kw": keyword_ranking(text, jobs),
        "hyb": hyb,
        "fin_emb": final_ranking(index, text, emb, retriever.EMBEDDING),
        "fin_hyb": final_ranking(index, text, hyb, retriever.HYBRID),
    }


# ---------------------------------------------------------------- scoring

def score(ranking: list[str], labels: dict[str, int]) -> dict[str, float | int | None]:
    return {
        "ndcg5": metrics.ndcg_at_k(ranking, labels, K_NDCG),
        "p5": metrics.precision_at_k(ranking, labels, K_PRECISION),
        "r10": metrics.recall_at_k(ranking, labels, K_RECALL),
        "rr": metrics.reciprocal_rank(ranking, labels),
        "first": metrics.first_strong_rank(ranking, labels),
    }


def mean(rows: list[dict], key: str) -> float:
    return sum(row[key] for row in rows) / len(rows)


def means(results: dict[str, dict], side: str) -> dict[str, float]:
    return {key: mean([r[side] for r in results.values()], key) for key in METRICS}


def worse(results: dict[str, dict], side: str, than: str, key: str) -> list[str]:
    """Resumes where `side` scores below `than` on `key`."""
    return [name for name in sorted(results) if results[name][side][key] < results[name][than][key] - 1e-9]


# ---------------------------------------------------------------- report

def _row(label: str, values: dict[str, float], width: int, compare: dict[str, float] | None = None) -> str:
    cells = " ".join(f"{values[key]:>6.3f}" for key in METRICS)
    if compare:
        cells += "   " + " ".join(f"{values[key] - compare[key]:>+6.3f}" for key in METRICS)
    return f"{label:<{width}} {cells}"


def summary(results: dict[str, dict], baseline: dict | None, n_jobs: int) -> list[str]:
    width = 38
    head = " ".join(f"{name:>6}" for name in METRIC_NAMES)
    lines = [f"Means over {len(results)} resumes", f"{'':<{width}} {head}   change (vs the row named)"]
    lines.append("-" * (width + 1 + len(head) + 3 + len(head)))
    m = {side: means(results, side) for side in METHODS}
    usable = baseline and baseline.get("jobs") == n_jobs and baseline.get("embedding_model") == config.EMBEDDING_MODEL
    if usable:
        base = baseline["mean"]
        lines.append(_row("baseline: embeddings", base["emb"], width))
        lines.append(_row("baseline: keywords", base["kw"], width))
        lines.append(_row("1. + negation: embeddings", m["emb"], width, base["emb"]) + "  vs baseline embeddings")
        lines.append(_row("1. + negation: keywords", m["kw"], width, base["kw"]) + "  vs baseline keywords")
    else:
        lines.append("(no comparable baseline: eval/results/baseline.json missing or from another index)")
        lines.append(_row("embeddings", m["emb"], width))
        lines.append(_row("keywords", m["kw"], width))
    lines.append(_row("2. hybrid (RRF, k=60)", m["hyb"], width, m["emb"]) + "  vs embeddings")
    lines.append(_row("3. final: emb top 10 by skill score", m["fin_emb"], width, m["emb"]) + "  vs embeddings")
    lines.append(_row("3. final: hyb top 10 by skill score", m["fin_hyb"], width, m["hyb"]) + "  vs hybrid")
    lines.append("   (a final order holds the same 10 jobs as its retrieval, so its R@10 is unchanged)")
    return lines


def per_resume(results: dict[str, dict], labels: dict[str, dict[str, int]], key: str, title: str) -> list[str]:
    name_w = max(len("resume"), *(len(n) for n in results))
    head = " ".join(f"{side:>7}" for side in METHODS)
    lines = [title, f"{'resume':<{name_w}} {'str/par':>7} | {head}"]
    lines.append("-" * len(lines[-1]))
    for name in sorted(results):
        counts = list(labels[name].values())
        cells = " ".join(f"{results[name][side][key]:>7.3f}" for side in METHODS)
        flag = "  < hybrid worse than emb" if name in worse(results, "hyb", "emb", key) else ""
        lines.append(f"{name:<{name_w}} {f'{counts.count(2)}/{counts.count(1)}':>7} | {cells}{flag}")
    return lines


def report(results: dict[str, dict], labels: dict[str, dict[str, int]], n_jobs: int,
           baseline: dict | None) -> str:
    lines = [
        "SkillScan retrieval eval",
        f"  {len(results)} resumes, {n_jobs} jobs, embedding model {config.EMBEDDING_MODEL}",
        "  MRR = mean of 1/rank of the first strong fit. Methods: " + ", ".join(METHODS),
        "",
        *summary(results, baseline, n_jobs),
        "",
        *per_resume(results, labels, "r10", "Recall@10 per resume"),
        "",
        *per_resume(results, labels, "ndcg5", "nDCG@5 per resume"),
        "",
    ]
    m_emb, m_hyb = means(results, "emb"), means(results, "hyb")
    verdict = "beats" if m_hyb["r10"] > m_emb["r10"] + 1e-9 else "does not beat"
    lines.append(f"Decision rule: hybrid mean R@10 {m_hyb['r10']:.3f} {verdict} embeddings {m_emb['r10']:.3f}.")
    for key, name in zip(METRICS, METRIC_NAMES):
        names = worse(results, "hyb", "emb", key)
        lines.append(f"  Worse with hybrid than embeddings on {name}: {', '.join(names) if names else 'none'}")
    return "\n".join(line.rstrip() for line in lines)


def top_report(name: str, rankings: dict[str, list[str]], labels: dict[str, int], titles: dict[str, str],
               n: int) -> str:
    sides = ("emb", "kw", "hyb", "fin_hyb")

    def cell(job_id: str) -> str:
        return f"[{labels.get(job_id, 0)}] {job_id} {titles[job_id][:20]:<20}"

    lines = [name, "     " + " | ".join(f"{METHODS[side][:31]:<31}" for side in sides)]
    for rank in range(n):
        lines.append(f"  {rank + 1:>2}. " + " | ".join(cell(rankings[side][rank]) for side in sides))
    return "\n".join(line.rstrip() for line in lines)


def as_data(results: dict[str, dict], rankings: dict[str, dict[str, list[str]]], n_jobs: int) -> dict:
    """Machine-readable results: metrics and the top 10 of every method, per resume and on average."""
    sides = list(next(iter(results.values())))
    return {
        "embedding_model": config.EMBEDDING_MODEL,
        "jobs": n_jobs,
        "mean": {side: {key: round(value, 4) for key, value in means(results, side).items()} for side in sides},
        "resumes": {
            name: {side: {**{key: round(results[name][side][key], 4) for key in METRICS},
                          "first": results[name][side]["first"], "top10": rankings[name][side][:10]}
                   for side in sides}
            for name in sorted(results)
        },
    }


# ---------------------------------------------------------------- main

def run(index: retriever.JobIndex, show_top: int = 0, json_path: Path | None = None,
        baseline: dict | None = None) -> str:
    jobs = load_jobs()
    job_ids = [job.job_id for job in jobs]
    labels = load_labels(job_ids=set(job_ids))
    n_indexed = index.check()
    if n_indexed != len(jobs):
        raise EvalError(f"The index holds {n_indexed} jobs but jobs.json has {len(jobs)}. "
                        "Rebuild it: python backend/scripts/seed_jobs.py")

    results, tops, all_rankings = {}, [], {}
    titles = {job.job_id: job.title for job in jobs}
    for name in sorted(labels):
        text = read_resume(RESUMES_DIR / name)
        rankings = rankings_for(index, text, jobs, job_ids)
        all_rankings[name] = rankings
        results[name] = {side: score(rankings[side], labels[name]) for side in METHODS}
        if show_top:
            tops.append(top_report(name, rankings, labels[name], titles, min(show_top, len(job_ids))))

    if json_path:
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(json.dumps(as_data(results, all_rankings, len(jobs)), indent=2) + "\n", encoding="utf-8")
    out = report(results, labels, len(jobs), baseline)
    if tops:
        out += "\n\nTop jobs per resume ([label] job title)\n\n" + "\n\n".join(tops)
    return out


def main(argv: list[str] | None = None, index: retriever.JobIndex | None = None) -> int:
    ap = argparse.ArgumentParser(description="Score the retriever against eval/labels.json.")
    ap.add_argument("--show-top", type=int, default=0, metavar="N", help="also list each resume's top N jobs")
    ap.add_argument("--json", type=Path, metavar="PATH", help="also write the results as JSON")
    ap.add_argument("--baseline", type=Path, default=BASELINE_PATH, metavar="PATH",
                    help="results to compare against (default eval/results/baseline.json)")
    args = ap.parse_args(argv)
    sys.stdout.reconfigure(errors="replace")
    try:
        if index is None:
            # Offline: use the cached model, never reach for the network. Quiet: no progress
            # bars or "offline mode" notices, so two runs print the same bytes.
            for name, value in (("HF_HUB_OFFLINE", "1"), ("TRANSFORMERS_OFFLINE", "1"),
                                ("HF_HUB_DISABLE_PROGRESS_BARS", "1"), ("HF_HUB_VERBOSITY", "error"),
                                ("TRANSFORMERS_VERBOSITY", "error")):
                os.environ.setdefault(name, value)
            index = retriever.JobIndex()
        print(run(index, show_top=max(0, args.show_top), json_path=args.json, baseline=load_baseline(args.baseline)))
    except retriever.IndexMismatch as e:
        print(f"Error: {e}")
        return 1
    except EvalError as e:
        print(f"Error: {e}")
        return 1
    except OSError as e:
        print(f"Error: {e}\nIf the embedding model is not cached yet, run backend/scripts/seed_jobs.py once.")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
