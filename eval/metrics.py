"""Ranking metrics for the retrieval eval.

`ranking` is a list of job IDs, best first. `labels` maps job IDs to 2 (strong fit)
or 1 (partial fit); any job not in `labels` counts as 0.
"""
import math

STRONG = 2


def _gain(label: int) -> float:
    return 2.0**label - 1.0  # 2 -> 3, 1 -> 1, 0 -> 0: a strong fit counts three times a partial one


def _dcg(labels_in_order: list[int]) -> float:
    return sum(_gain(label) / math.log2(rank + 1) for rank, label in enumerate(labels_in_order, 1))


def ndcg_at_k(ranking: list[str], labels: dict[str, int], k: int) -> float:
    """DCG of the top k, divided by the DCG of the best possible top k."""
    ideal = _dcg(sorted(labels.values(), reverse=True)[:k])
    if ideal == 0:
        return 0.0
    return _dcg([labels.get(job_id, 0) for job_id in ranking[:k]]) / ideal


def precision_at_k(ranking: list[str], labels: dict[str, int], k: int) -> float:
    """Share of the top k that fit at all (label 1 or 2)."""
    return sum(1 for job_id in ranking[:k] if labels.get(job_id, 0) > 0) / k


def recall_at_k(ranking: list[str], labels: dict[str, int], k: int) -> float:
    """Share of all fitting jobs (label 1 or 2) that appear in the top k."""
    relevant = {job_id for job_id, label in labels.items() if label > 0}
    if not relevant:
        return 0.0
    return len(relevant & set(ranking[:k])) / len(relevant)


def first_strong_rank(ranking: list[str], labels: dict[str, int]) -> int | None:
    """1-based rank of the first strong fit, or None if no strong fit is ranked."""
    for rank, job_id in enumerate(ranking, 1):
        if labels.get(job_id, 0) >= STRONG:
            return rank
    return None


def reciprocal_rank(ranking: list[str], labels: dict[str, int]) -> float:
    """1 / rank of the first strong fit; 0 if none is ranked. Averaged over resumes, this is MRR."""
    rank = first_strong_rank(ranking, labels)
    return 1.0 / rank if rank else 0.0
