"""Measure how well the retriever ranks jobs against labeled resumes.

    .venv/Scripts/python.exe eval/run_eval.py               # table of metrics
    .venv/Scripts/python.exe eval/run_eval.py --show-top 5  # and each resume's top jobs

Ranks every job in backend/data/jobs.json for each resume in eval/resumes/ two ways:
the real JobIndex.search() (local embeddings, no LLM), and a keyword-overlap baseline
built on the skills taxonomy. Scores both against eval/labels.json (see LABELING.md).

Runs offline: no API key, no network. Needs the index built by backend/scripts/seed_jobs.py
and the embedding model in the local cache (seeding downloads it once).
"""
import argparse
import json
import math
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend import config, parser, retriever, skills  # noqa: E402
from backend.scripts import seed_jobs  # noqa: E402
from eval import metrics  # noqa: E402

EVAL_DIR = ROOT / "eval"
LABELS_PATH = EVAL_DIR / "labels.json"
RESUMES_DIR = EVAL_DIR / "resumes"
K_NDCG = K_PRECISION = 5
K_RECALL = 10
WORST_N = 3
METRICS = ("ndcg5", "p5", "r10", "rr")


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


# ---------------------------------------------------------------- rankers

def embedding_ranking(index: retriever.JobIndex, resume_text: str, job_ids: list[str]) -> list[str]:
    """Every job, best first, as JobIndex.search() ranks them."""
    ranked = [r.job.job_id for r in index.search(resume_text, k=len(job_ids))]
    stale = sorted(set(ranked) - set(job_ids))
    if stale:
        raise EvalError(f"The index holds jobs not in jobs.json ({', '.join(stale[:5])}). "
                        "Rebuild it: python backend/scripts/seed_jobs.py")
    return ranked + sorted(set(job_ids) - set(ranked))  # any job search left out goes last


def keyword_ranking(resume_text: str, jobs) -> list[str]:
    """Baseline: cosine overlap of taxonomy skills found in the resume and in each posting.

    Plain keyword matching: a hedged ("learning Docker") or negated ("no experience
    with Docker") mention counts the same as a real one.
    """
    have = set(skills.match_skills(resume_text))

    def score(job) -> float:
        want = set(skills.match_skills(f"{job.title}\n{job.description}"))
        if not have or not want:
            return 0.0
        return len(have & want) / math.sqrt(len(have) * len(want))

    return [job.job_id for job in sorted(jobs, key=lambda job: (-score(job), job.job_id))]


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


def worst(results: dict[str, dict]) -> list[str]:
    """The WORST_N resumes the embeddings rank worst: lowest nDCG@5, then lowest RR, then by name."""
    order = sorted(results, key=lambda name: (results[name]["emb"]["ndcg5"], results[name]["emb"]["rr"], name))
    return order[:WORST_N]


# ---------------------------------------------------------------- report

def _cells(s: dict) -> str:
    first = "-" if s["first"] is None else str(s["first"])
    return f"{s['ndcg5']:>6.3f} {s['p5']:>5.2f} {s['r10']:>5.2f} {s['rr']:>5.2f} {first:>4}"


def report(results: dict[str, dict], labels: dict[str, dict[str, int]], n_jobs: int, model: str) -> str:
    name_w = max(len("resume"), *(len(n) for n in results))
    head = f"{'nDCG@5':>6} {'P@5':>5} {'R@10':>5} {'RR':>5} {'1st':>4}"
    lines = [
        "SkillScan retrieval eval",
        f"  {len(results)} resumes, {n_jobs} jobs, embedding model {model}",
        f"  strong/partial = labeled 2s/1s; RR = 1/rank of the first strong fit (mean = MRR);"
        f" 1st = that rank",
        "",
        f"{'':<{name_w}} {'':>7} | {'embeddings':^{len(head)}} | {'keywords':^{len(head)}}",
        f"{'resume':<{name_w}} {'str/par':>7} | {head} | {head}",
    ]
    rule = "-" * len(lines[-1])
    lines.append(rule)
    flagged = set(worst(results))
    for name in sorted(results):
        counts = list(labels[name].values())
        tally = f"{counts.count(2)}/{counts.count(1)}"
        flag = "  << worst" if name in flagged else ""
        lines.append(f"{name:<{name_w}} {tally:>7} | {_cells(results[name]['emb'])} | "
                     f"{_cells(results[name]['kw'])}{flag}")
    lines.append(rule)

    def mean_cells(side: str) -> str:
        rows = [r[side] for r in results.values()]
        return " ".join(f"{mean(rows, key):>{w}.3f}" for key, w in zip(METRICS, (6, 5, 5, 5))) + f" {'':>4}"

    lines.append(f"{'mean':<{name_w}} {'':>7} | {mean_cells('emb')} | {mean_cells('kw')}")
    lines.append("")
    diffs = []
    for key, label in zip(METRICS, ("nDCG@5", "P@5", "R@10", "MRR")):
        diff = mean([r["emb"] for r in results.values()], key) - mean([r["kw"] for r in results.values()], key)
        diffs.append(f"{label} {diff:+.3f}")
    lines.append("Embeddings minus keywords (mean): " + ", ".join(diffs))
    lines.append(f"Worst-ranked by embeddings (nDCG@5, then RR): {', '.join(worst(results))}")
    return "\n".join(line.rstrip() for line in lines)


def top_report(name: str, rankings: dict[str, list[str]], labels: dict[str, int], titles: dict[str, str],
               n: int) -> str:
    def cell(job_id: str) -> str:
        return f"[{labels.get(job_id, 0)}] {job_id} {titles[job_id][:28]:<28}"

    lines = [f"{name}", f"     {'embeddings':<41} | keywords"]
    for rank in range(n):
        lines.append(f"  {rank + 1:>2}. {cell(rankings['emb'][rank])} | {cell(rankings['kw'][rank])}")
    return "\n".join(lines)


# ---------------------------------------------------------------- main

def as_data(results: dict[str, dict], rankings: dict[str, dict[str, list[str]]], n_jobs: int) -> dict:
    """Machine-readable results: metrics and the top 10 of every method, per resume and on average."""
    sides = sorted(next(iter(results.values())))
    return {
        "embedding_model": config.EMBEDDING_MODEL,
        "jobs": n_jobs,
        "mean": {side: {key: round(mean([r[side] for r in results.values()], key), 4) for key in METRICS}
                 for side in sides},
        "resumes": {
            name: {side: {**{key: round(results[name][side][key], 4) for key in METRICS},
                          "first": results[name][side]["first"], "top10": rankings[name][side][:10]}
                   for side in sides}
            for name in sorted(results)
        },
    }


def run(index: retriever.JobIndex, show_top: int = 0, json_path: Path | None = None) -> str:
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
        rankings = {"emb": embedding_ranking(index, text, job_ids), "kw": keyword_ranking(text, jobs)}
        all_rankings[name] = rankings
        results[name] = {side: score(ranking, labels[name]) for side, ranking in rankings.items()}
        if show_top:
            tops.append(top_report(name, rankings, labels[name], titles, min(show_top, len(job_ids))))

    if json_path:
        json_path.parent.mkdir(parents=True, exist_ok=True)
        json_path.write_text(json.dumps(as_data(results, all_rankings, len(jobs)), indent=2) + "\n", encoding="utf-8")
    out = report(results, labels, len(jobs), config.EMBEDDING_MODEL)  # index.check() confirmed it
    if tops:
        out += "\n\nTop jobs per resume ([label] job title)\n\n" + "\n\n".join(tops)
    return out


def main(argv: list[str] | None = None, index: retriever.JobIndex | None = None) -> int:
    ap = argparse.ArgumentParser(description="Score the retriever against eval/labels.json.")
    ap.add_argument("--show-top", type=int, default=0, metavar="N", help="also list each resume's top N jobs")
    ap.add_argument("--json", type=Path, metavar="PATH", help="also write the results as JSON")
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
        print(run(index, show_top=max(0, args.show_top), json_path=args.json))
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
