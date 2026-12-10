"""Retriever and job-seeding tests. A fake embedder stands in for the model: no download, no network."""
import hashlib
import json
import math
import re

import pytest

from backend import config, retriever, skills
from backend.schemas import Job
from backend.scripts import seed_jobs, try_retriever

SECRET = "zebraprivate9137"


def fake_embed(texts: list[str]) -> list[list[float]]:
    """Hashed bag of words: shared words mean higher similarity. Like the real model, it ignores long tails."""
    vectors = []
    for text in texts:
        v = [0.0] * 256
        for word in re.findall(r"[a-z0-9+#]+", text.lower())[:100]:
            v[int(hashlib.md5(word.encode()).hexdigest(), 16) % 256] += 1.0
        norm = math.sqrt(sum(x * x for x in v)) or 1.0
        vectors.append([x / norm for x in v])
    return vectors


@pytest.fixture(autouse=True)
def no_real_model(monkeypatch, tmp_path):
    def refuse(name):
        raise AssertionError("tests must not load the embedding model")

    monkeypatch.setattr(retriever, "_load_model", refuse)
    monkeypatch.setattr(config, "CHROMA_PATH", str(tmp_path / "chroma"))
    monkeypatch.setattr(config, "EMBEDDING_MODEL", "fake-model")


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


def test_seed_script_rebuilds_appends_and_survives_a_bad_file(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(retriever, "embed_texts", fake_embed)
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


def test_try_retriever_prints_jobs_but_not_resume_text(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(retriever, "embed_texts", fake_embed)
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
