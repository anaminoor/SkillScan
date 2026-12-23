"""Eval tests: the metric math on hand-made rankings, labels.json, and the script end to end
on a fake embedder (no model, no network)."""
import json
import math

import pytest

from backend import retriever
from backend.tests.fakes import fake_embed
from eval import metrics, run_eval

# ---------------------------------------------------------------- metrics

RANKING = ["a", "b", "c", "d", "e", "f"]
LABELS = {"b": 2, "d": 1, "g": 2}  # "g" is never ranked


def test_ndcg_at_5_by_hand():
    # Gains 2^label - 1: strong 3, partial 1. Discount 1 / log2(rank + 1).
    dcg = 3 / math.log2(3) + 1 / math.log2(5)  # b at rank 2, d at rank 4
    ideal = 3 / math.log2(2) + 3 / math.log2(3) + 1 / math.log2(4)  # 2, 2, 1
    assert metrics.ndcg_at_k(RANKING, LABELS, 5) == pytest.approx(dcg / ideal)
    assert metrics.ndcg_at_k(RANKING, LABELS, 5) == pytest.approx(0.43085, abs=1e-5)


def test_precision_recall_and_reciprocal_rank_by_hand():
    assert metrics.precision_at_k(RANKING, LABELS, 5) == pytest.approx(2 / 5)  # b, d
    assert metrics.recall_at_k(RANKING, LABELS, 10) == pytest.approx(2 / 3)  # g never found
    assert metrics.first_strong_rank(RANKING, LABELS) == 2
    assert metrics.reciprocal_rank(RANKING, LABELS) == pytest.approx(0.5)


def test_perfect_and_empty_rankings():
    perfect = ["g", "b", "d", "a"]
    assert metrics.ndcg_at_k(perfect, LABELS, 5) == pytest.approx(1.0)
    assert metrics.recall_at_k(perfect, LABELS, 10) == 1.0
    assert metrics.reciprocal_rank(perfect, LABELS) == 1.0

    only_partial = {"a": 1}
    assert metrics.first_strong_rank(RANKING, only_partial) is None
    assert metrics.reciprocal_rank(RANKING, only_partial) == 0.0
    assert metrics.ndcg_at_k(RANKING, {}, 5) == 0.0
    assert metrics.recall_at_k(RANKING, {}, 10) == 0.0


def test_a_strong_fit_outweighs_a_partial_one():
    labels = {"x": 2, "y": 1}
    assert metrics.ndcg_at_k(["x", "y"], labels, 5) > metrics.ndcg_at_k(["y", "x"], labels, 5)


# ---------------------------------------------------------------- labels

def test_labels_file_is_valid_and_covers_every_resume():
    labels = run_eval.load_labels()
    assert set(labels) == {p.name for p in run_eval.RESUMES_DIR.glob("*.txt")}
    assert len(labels) >= 10


def write_case(tmp_path, resumes: dict, files: list[str]):
    (tmp_path / "resumes").mkdir()
    for name in files:
        (tmp_path / "resumes" / name).write_text("Some resume", encoding="utf-8")
    path = tmp_path / "labels.json"
    path.write_text(json.dumps({"resumes": resumes}), encoding="utf-8")
    return path, tmp_path / "resumes"


def test_label_problems_are_all_reported(tmp_path):
    path, folder = write_case(tmp_path, {
        "a.txt": {"labels": {"j_1": 1, "j_9": 3}, "unsure": {"j_8": "?"}},
        "ghost.txt": {"labels": {"j_1": 2}},
    }, files=["a.txt", "b.txt"])
    with pytest.raises(run_eval.EvalError) as caught:
        run_eval.load_labels(path, folder, job_ids={"j_1", "j_2"})
    message = str(caught.value)
    for expected in ("ghost.txt: no such file", "b.txt: file has no labels", "unknown job j_9",
                     "j_9 is 3", "unsure note for unknown job j_8", "a.txt: needs at least one strong fit"):
        assert expected in message


def test_good_labels_load(tmp_path):
    path, folder = write_case(tmp_path, {"a.txt": {"labels": {"j_1": 2, "j_2": 1}}}, files=["a.txt"])
    assert run_eval.load_labels(path, folder, job_ids={"j_1", "j_2"}) == {"a.txt": {"j_1": 2, "j_2": 1}}


# ---------------------------------------------------------------- baseline and script

def test_keyword_baseline_ranks_by_skill_overlap_with_ties_by_id():
    from backend.schemas import Job

    jobs = [
        Job(job_id="z", title="Painter", company="Co", description="Brushes and walls"),
        Job(job_id="y", title="Gardener", company="Co", description="Spades and soil"),
        Job(job_id="b", title="Backend", company="Co", description="Python and Django"),
        Job(job_id="a", title="Frontend", company="Co", description="React and CSS"),
    ]
    ranking = run_eval.keyword_ranking("I build Django apps in Python", jobs)
    assert ranking == ["b", "a", "y", "z"]  # no overlap: by job_id


@pytest.fixture
def fake_index():
    index = retriever.JobIndex(embed=fake_embed)
    index.add(run_eval.load_jobs())
    return index


def test_script_reports_every_resume_and_is_deterministic(fake_index, capsys):
    assert run_eval.main([], index=fake_index) == 0
    first = capsys.readouterr().out
    assert run_eval.main([], index=fake_index) == 0
    assert capsys.readouterr().out == first

    for name in run_eval.load_labels():
        assert first.count(name) >= 2  # in the Recall@10 and the nDCG@5 tables
    for line in ("2. hybrid (RRF, k=60)", "3. final: hyb top 10 by skill score", "Decision rule: hybrid mean R@10"):
        assert line in first
    # The committed baseline was made with the real model, so it is not compared with the fake one.
    assert "no comparable baseline" in first


def test_script_can_list_top_jobs_and_write_json(fake_index, capsys, tmp_path):
    path = tmp_path / "run.json"
    assert run_eval.main(["--show-top", "3", "--json", str(path)], index=fake_index) == 0
    out = capsys.readouterr().out
    assert "Top jobs per resume" in out and "   3. [" in out and "   4. [" not in out
    data = json.loads(path.read_text(encoding="utf-8"))
    assert set(data["mean"]) == set(run_eval.METHODS)
    for result in data["resumes"].values():
        assert all(len(result[side]["top10"]) == 10 for side in run_eval.METHODS)


def test_final_order_is_the_top_10_resorted_by_skill_score(fake_index):
    text = run_eval.read_resume(run_eval.RESUMES_DIR / "frontend_dev.txt")
    job_ids = [job.job_id for job in run_eval.load_jobs()]
    retrieval = run_eval.search_ranking(fake_index, text, job_ids)
    final = run_eval.final_ranking(fake_index, text, retrieval, "embedding")
    assert sorted(final) == sorted(job_ids)
    assert set(final[:10]) == set(retrieval[:10]) and final[10:] == retrieval[10:]


def test_baseline_is_compared_when_it_matches(fake_index, capsys, tmp_path):
    path = tmp_path / "base.json"
    assert run_eval.main(["--json", str(path)], index=fake_index) == 0
    capsys.readouterr()
    assert run_eval.main(["--baseline", str(path)], index=fake_index) == 0
    out = capsys.readouterr().out
    assert "baseline: embeddings" in out and "1. + negation: embeddings" in out


def test_script_refuses_a_stale_index(capsys):
    index = retriever.JobIndex(embed=fake_embed)
    index.add(run_eval.load_jobs()[:5])
    assert run_eval.main([], index=index) == 1
    assert "Rebuild it" in capsys.readouterr().out
