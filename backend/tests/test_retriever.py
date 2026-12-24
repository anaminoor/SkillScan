"""Retriever and job-seeding tests. A fake embedder stands in for the model: no download, no network."""
import json

import pytest

from backend import config, retriever, skills
from backend.schemas import Job, RequiredSkill
from backend.scripts import seed_jobs, try_retriever
from backend.tests.fakes import fake_embed

SECRET = "zebraprivate9137"


@pytest.fixture
def index():
    return retriever.JobIndex(embed=fake_embed)


def job(job_id: str, title: str, description: str, company: str = "Co") -> Job:
    return Job(job_id=job_id, title=title, company=company, description=description)


JOBS = [
    job("a", "Data Engineer", "Spark Airflow Kafka pipelines warehouse ingestion"),
    job("b", "Frontend Developer", "React TypeScript CSS components accessibility"),
    job("c", "DevOps Engineer", "Kubernetes Terraform Docker monitoring deployment"),
]


# ---------------------------------------------------------------- chunking

def test_chunk_text_keeps_lines_whole_and_loses_nothing():
    lines = [f"- bullet number {i} about building things" for i in range(40)]
    chunks = retriever.chunk_text("\n".join(lines))
    assert len(chunks) > 1
    assert all(len(c) <= retriever.CHUNK_CHARS for c in chunks)
    assert "\n".join(chunks).splitlines() == lines


def test_chunk_text_splits_a_very_long_line_on_words():
    words = [f"word{i}" for i in range(500)]
    chunks = retriever.chunk_text(" ".join(words))
    assert all(len(c) <= retriever.CHUNK_CHARS for c in chunks)
    assert " ".join(chunks).split() == words


def test_chunk_text_handles_blank_and_unbroken_input():
    assert retriever.chunk_text(" \n\n ") == []
    assert "".join(retriever.chunk_text("x" * 1000)) == "x" * 1000


# ---------------------------------------------------------------- index and search

def test_search_ranks_the_relevant_job_first(index):
    assert index.add(JOBS) == 3 and index.count() == 3
    results = index.search("Built Kubernetes deployment tooling with Terraform and Docker")
    assert [r.job.job_id for r in results][0] == "c"
    assert results[0].similarity > results[1].similarity
    assert results[0].job == JOBS[2]  # full details come back


def test_matches_deep_inside_long_texts_are_found(index):
    filler = "\n".join(f"gardening cooking cycling painting hobby{i}" for i in range(60))
    other = "\n".join(f"accounting payroll invoices ledger{i}" for i in range(60))
    shared = "\nkubernetes terraform helm ansible"
    whole_resume, whole_job = fake_embed([filler + shared, other + shared])
    assert sum(a * b for a, b in zip(whole_resume, whole_job)) < 0.1  # unsplit, the shared line is never read

    index.add([job("deep", "Role A", other + shared), job("none", "Role B", "sales marketing outreach campaigns")])
    results = index.search(filler + shared)
    assert results[0].job.job_id == "deep"
    assert results[0].similarity > results[1].similarity + 0.1


def test_each_job_appears_once_and_k_is_respected(index):
    long = "\n".join(f"python backend services number{i}" for i in range(80))
    index.add([job("long", "Python Developer", long), *JOBS])
    ids = [r.job.job_id for r in index.search("python backend services", k=3)]
    assert len(ids) == 3 and len(set(ids)) == 3 and ids[0] == "long"


def test_re_adding_a_job_replaces_its_passages(index):
    long = "\n".join(f"obsolete cobol mainframe line{i}" for i in range(80))
    index.add([job("x", "Role", long)])
    index.add([job("x", "Role", "rust systems programming")])
    assert index.count() == 1
    assert index._collection.count() == 1
    assert index.search("anything")[0].job.description == "rust systems programming"


def test_stored_skills_returns_only_llm_skills_by_request_key(index):
    python = [RequiredSkill(skill="Python", importance="high")]
    jobs = [j.model_copy(update={"required_skills": python}) for j in JOBS]
    assert index.stored_skills() == {}
    index.add(jobs, skills_keys={"a": "key-a", "b": "key-b"})  # c's skills came from keywords
    assert index.stored_skills() == {"key-a": python, "key-b": python}
    index.add([jobs[0]])  # re-added without a key: no longer counts as done
    assert set(index.stored_skills()) == {"key-b"}


def test_all_jobs_lists_each_job_once_with_its_skills(index):
    python = [RequiredSkill(skill="Python", importance="high")]
    assert index.all_jobs() == []
    index.add([j.model_copy(update={"required_skills": python}) for j in reversed(JOBS)])
    listed = index.all_jobs()
    assert [j.job_id for j in listed] == ["a", "b", "c"]  # one per job, not per passage, by id
    assert listed[0].title == "Data Engineer" and listed[0].required_skills == python


def test_empty_index_or_resume_returns_nothing(index):
    assert index.search("python") == []
    index.add(JOBS)
    assert index.search("  \n ") == []
    assert index.search("python", k=0) == []


def test_resume_text_is_never_stored(index, tmp_path):
    index.add(JOBS)
    passages = index._collection.count()
    index.search(f"{SECRET} Kubernetes Terraform\n" * 50)
    assert index._collection.count() == passages
    stored = b"".join(p.read_bytes() for p in (tmp_path / "chroma").rglob("*") if p.is_file())
    assert b"Terraform" in stored  # job text is there, so the scan can see stored text
    assert SECRET.encode() not in stored


def test_changing_the_embedding_model_is_reported(index, monkeypatch):
    index.add(JOBS)
    monkeypatch.setattr(config, "EMBEDDING_MODEL", "another-model")
    stale = retriever.JobIndex(embed=fake_embed)
    with pytest.raises(retriever.IndexMismatch, match="seed_jobs"):
        stale.search("python")
    with pytest.raises(retriever.IndexMismatch):
        stale.add(JOBS)
    stale.reset()
    assert stale.add(JOBS) == 3


# ---------------------------------------------------------------- seeding

def write_csv(path, rows: list[str]):
    path.write_text("Job Title,Employer,Job Description\n" + "\n".join(rows) + "\n", encoding="utf-8")
    return path


MAPPING = {"title": "Job Title", "company": "Employer", "description": "Job Description"}


def test_load_jobs_maps_csv_columns_and_skips_unusable_rows(tmp_path):
    source = write_csv(tmp_path / "kaggle.csv", [
        'Analyst,Acme,"SQL, Excel\nand dashboards"',
        ",Acme,No title here",
        "Engineer,,Builds things",
        'Analyst,Acme,"SQL, Excel\nand dashboards"',  # duplicate
        "Empty,Acme,",
    ])
    jobs, skipped = seed_jobs.load_jobs(source, MAPPING)
    assert [j.title for j in jobs] == ["Analyst", "Engineer"] and skipped == 3
    assert jobs[0].description == "SQL, Excel\nand dashboards"
    assert jobs[1].company == "Unknown company"
    assert jobs[0].job_id == seed_jobs.load_jobs(source, MAPPING)[0][0].job_id  # stable ids
    assert len(seed_jobs.load_jobs(source, MAPPING, limit=1)[0]) == 1


def test_load_jobs_explains_a_wrong_mapping(tmp_path):
    source = write_csv(tmp_path / "kaggle.csv", ["Analyst,Acme,SQL"])
    with pytest.raises(ValueError, match="No column named 'Title'.*Job Title"):
        seed_jobs.load_jobs(source, {"title": "Title"})
    with pytest.raises(ValueError, match="No usable rows"):
        seed_jobs.load_jobs(source)  # unmapped: no "title" column
    with pytest.raises(ValueError):
        seed_jobs.parse_mapping(["salary=Pay"])


def test_seed_script_rebuilds_appends_and_survives_a_bad_file(tmp_path, capsys):
    first = tmp_path / "a.json"
    first.write_text(json.dumps([{"job_id": "1", "title": "T1", "company": "C", "description": "python"}]))
    second = write_csv(tmp_path / "b.csv", ["Analyst,Acme,SQL"])
    maps = ["--map", "title=Job Title", "--map", "company=Employer", "--map", "description=Job Description"]

    assert seed_jobs.main(["--source", str(first)]) == 0
    assert seed_jobs.main(["--source", str(second), *maps, "--append"]) == 0
    assert retriever.JobIndex().count() == 2
    assert seed_jobs.main(["--source", str(second), *maps]) == 0
    assert retriever.JobIndex().count() == 1

    broken = tmp_path / "broken.json"
    broken.write_text("{not json")
    assert seed_jobs.main(["--source", str(broken)]) == 1
    assert seed_jobs.main(["--source", str(tmp_path / "missing.csv")]) == 1
    assert retriever.JobIndex().count() == 1  # the index is untouched
    assert "Error" in capsys.readouterr().out


def test_try_retriever_prints_jobs_but_not_resume_text(tmp_path, capsys):
    resume = tmp_path / "resume.txt"
    resume.write_text(f"{SECRET}\nKubernetes Terraform Docker\n", encoding="utf-8")
    assert try_retriever.main(["x", str(resume)]) == 1  # not seeded yet
    retriever.JobIndex().add(JOBS)
    assert try_retriever.main(["x", str(resume)]) == 0
    out = capsys.readouterr().out
    assert "#01" in out and "DevOps Engineer" in out
    assert SECRET not in out


# ---------------------------------------------------------------- bundled data

def test_bundled_jobs_are_valid_and_varied():
    jobs, skipped = seed_jobs.load_jobs(seed_jobs.DEFAULT_SOURCE)
    assert skipped == 0 and len(jobs) >= 40
    assert len({j.job_id for j in jobs}) == len(jobs)
    assert len({(j.title, j.company) for j in jobs}) == len(jobs)
    assert len({j.title for j in jobs}) >= 35
    for j in jobs:
        assert 30 <= len(j.description.split()) <= 300, j.title
        assert len(skills.match_skills(j.description)) >= 3, j.title


# ---------------------------------------------------------------- hybrid (reciprocal rank fusion)

def test_ranks_by_hand():
    scores = {"a": 0.9, "b": 0.5, "c": 0.5, "d": 0.1, "e": 0.0}
    assert retriever.ranks(scores) == {"a": 1, "b": 2, "c": 3, "d": 4, "e": 5}  # ties by job_id
    # keyword ranks: ties share the best rank, and no overlap is no rank at all
    assert retriever.ranks(scores, ties_share=True) == {"a": 1, "b": 2, "c": 2, "d": 4}


def test_reciprocal_rank_fusion_by_hand():
    fused = retriever.reciprocal_rank_fusion([{"a": 1, "b": 2}, {"b": 1, "c": 3}])
    assert fused == pytest.approx({"a": 1 / 61, "b": 1 / 62 + 1 / 61, "c": 1 / 63})
    assert retriever.RRF_K == 60


def test_keyword_overlap_by_hand():
    assert retriever.keyword_overlap({"Python", "SQL"}, {"Python", "Docker", "SQL", "Git"}) == pytest.approx(
        2 / (2 * 4) ** 0.5)
    assert retriever.keyword_overlap(set(), {"Python"}) == 0.0


def test_hybrid_order_is_the_fusion_of_both_rankings(index):
    index.add(JOBS)
    text = "Built React components and Docker images; wrote Airflow pipelines"
    embedding = [r.job.job_id for r in index.search(text, k=3, method=retriever.EMBEDDING)]
    keyword = retriever.ranks(index.keyword_scores(text), ties_share=True)
    fused = retriever.reciprocal_rank_fusion([{j: i for i, j in enumerate(embedding, 1)}, keyword])
    expected = sorted(fused, key=lambda j: (-fused[j], embedding.index(j)))
    hybrid = index.search(text, k=3, method=retriever.HYBRID)
    assert [r.job.job_id for r in hybrid] == expected
    # similarity stays the embedding similarity
    by_id = {r.job.job_id: r.similarity for r in index.search(text, k=3)}
    assert all(r.similarity == by_id[r.job.job_id] for r in hybrid)


def test_search_uses_the_configured_method(index, monkeypatch):
    index.add(JOBS)
    text = "Spark and Kafka pipelines, plus Kubernetes"
    hybrid = [r.job.job_id for r in index.search(text, k=3, method=retriever.HYBRID)]
    monkeypatch.setattr(retriever, "METHOD", retriever.HYBRID)
    assert [r.job.job_id for r in index.search(text, k=3)] == hybrid
    with pytest.raises(ValueError):
        index.search(text, method="bm25")


def test_keyword_sets_refresh_when_jobs_change(index):
    index.add(JOBS)
    assert set(index.keyword_scores("Rust")) == {"a", "b", "c"}
    index.add([job("d", "Systems Engineer", "Rust and C++")])
    assert index.keyword_scores("Rust")["d"] > 0
    index.reset()
    assert index.keyword_scores("Rust") == {}


def test_saved_skills_rebuild_the_same_index_without_the_llm(tmp_path, monkeypatch, capsys):
    """--export-skills then --skills-from (as the Docker build does): same skills, same keys, no LLM."""
    source = tmp_path / "jobs.json"
    rows = [{"job_id": "1", "title": "ML intern", "company": "C", "description": "Python and PyTorch."},
            {"job_id": "2", "title": "Analyst", "company": "D", "description": "SQL reports."}]
    source.write_text(json.dumps(rows))
    jobs, _ = seed_jobs.load_jobs(source)
    jobs[0].required_skills = [RequiredSkill(skill="Model Evaluation", importance="high")]  # as if from the LLM
    retriever.JobIndex().add(jobs, skills_keys={"1": "key-from-the-llm"})
    saved = tmp_path / "saved.json"
    assert seed_jobs.main(["--export-skills", str(saved)]) == 0
    before = [j.model_dump() for j in retriever.JobIndex().all_jobs()]

    def refuse(*args, **kwargs):
        raise AssertionError("asked the LLM")
    monkeypatch.setattr(seed_jobs.job_skills.llm, "generate_json", refuse)
    retriever.JobIndex().reset()
    assert seed_jobs.main(["--source", str(source), "--skills-from", str(saved)]) == 0
    assert [j.model_dump() for j in retriever.JobIndex().all_jobs()] == before
    assert retriever.JobIndex().skills_keys() == {"1": "key-from-the-llm", "2": ""}
    assert "2 jobs from saved.json, 0 by keyword" in capsys.readouterr().out

    rows[0]["description"] = "Python, PyTorch and Docker."  # edited since the export
    source.write_text(json.dumps(rows))
    assert seed_jobs.main(["--source", str(source), "--skills-from", str(saved)]) == 0
    edited = {j.job_id: j for j in retriever.JobIndex().all_jobs()}["1"]
    assert "Model Evaluation" not in [s.skill for s in edited.required_skills]  # keyword skills instead
    assert "1 by keyword" in capsys.readouterr().out


def test_the_saved_skills_cover_every_bundled_job_as_it_is_now():
    """The Docker build's index gets every job's stored skills only while this holds: after editing
    jobs.json, re-seed and run seed_jobs.py --export-skills backend/data/indexed_skills.json."""
    saved = json.loads((config.ROOT / "backend" / "data" / "indexed_skills.json").read_text(encoding="utf-8"))
    jobs, _ = seed_jobs.load_jobs(seed_jobs.DEFAULT_SOURCE)
    assert {j.job_id: seed_jobs.posting_hash(j) for j in jobs} == {k: v["posting"] for k, v in saved.items()}
    assert all(v["required_skills"] for v in saved.values())
