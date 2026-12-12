"""Job retrieval: index job descriptions in ChromaDB and rank them against a resume.

Privacy: only job text is stored. Resume text is embedded locally, used as a
query vector and dropped; it is never added to the index, written or logged.

The embedding model reads only the first 256 tokens of its input and silently
ignores the rest, so both resumes and job descriptions are split into passages.
"""
import json
import os
from collections.abc import Callable
from functools import lru_cache

from backend import config
from backend.schemas import Job, RequiredSkill, RetrievedJob

COLLECTION = "jobs"
CHUNK_CHARS = 380  # about 240 tokens for the densest skill lists, under the model's 256
MAX_RESUME_CHARS = 30_000
JOBS_PER_BATCH = 100

Embed = Callable[[list[str]], list[list[float]]]


class IndexMismatch(RuntimeError):
    """The index was built with a different embedding model."""


def chunk_text(text: str, limit: int = CHUNK_CHARS) -> list[str]:
    """Split into passages of at most `limit` characters, keeping lines (bullets) whole where possible."""
    pieces: list[str] = []
    for line in text.splitlines():
        line = line.strip()
        while len(line) > limit:
            cut = line.rfind(" ", 0, limit + 1)
            cut = cut if cut > 0 else limit
            pieces.append(line[:cut].strip())
            line = line[cut:].strip()
        if line:
            pieces.append(line)

    chunks: list[str] = []
    for piece in pieces:
        if chunks and len(chunks[-1]) + 1 + len(piece) <= limit:
            chunks[-1] = f"{chunks[-1]}\n{piece}"
        else:
            chunks.append(piece)
    return chunks


@lru_cache(maxsize=1)
def _load_model(name: str):
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")
    from sentence_transformers import SentenceTransformer  # heavy (torch): import only when needed

    return SentenceTransformer(name)


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Embed locally with EMBEDDING_MODEL. The first call may download the model."""
    model = _load_model(config.EMBEDDING_MODEL)
    return model.encode(texts, normalize_embeddings=True, show_progress_bar=False).tolist()


class JobIndex:
    def __init__(self, path: str | None = None, embed: Embed | None = None, model_name: str | None = None):
        import chromadb
        from chromadb.config import Settings

        self._embed = embed or embed_texts
        self._model_name = model_name or config.EMBEDDING_MODEL
        self._client = chromadb.PersistentClient(
            path=path or config.CHROMA_PATH, settings=Settings(anonymized_telemetry=False)
        )
        self._collection = self._open()

    def _open(self):
        # embedding_function=None: vectors are always supplied here, never computed by Chroma.
        return self._client.get_or_create_collection(
            COLLECTION,
            configuration={"hnsw": {"space": "cosine"}},
            metadata={"embedding_model": self._model_name},
            embedding_function=None,
        )

    def _check_model(self) -> None:
        stored = (self._collection.metadata or {}).get("embedding_model")
        if stored != self._model_name:
            raise IndexMismatch(
                f"The job index was built with {stored!r} but EMBEDDING_MODEL is {self._model_name!r}. "
                "Rebuild it with backend/scripts/seed_jobs.py."
            )

    def reset(self) -> None:
        self._client.delete_collection(COLLECTION)
        self._collection = self._open()

    def check(self) -> int:
        """Number of jobs; raises IndexMismatch if they were embedded with another model."""
        self._check_model()
        return self.count()

    def count(self) -> int:
        """Number of jobs (not passages) in the index."""
        return len(self._collection.get(where={"chunk": 0}, include=[])["ids"])

    def add(self, jobs: list[Job], skills_keys: dict[str, str] | None = None) -> int:
        """Add or replace jobs; returns how many were written.

        skills_keys maps a job_id to the key of the LLM request its skills came from
        (job_skills.request_key), so stored_skills() can hand them to a later run.
        """
        self._check_model()
        skills_keys = skills_keys or {}
        unique = list({j.job_id: j for j in jobs}.values())
        for start in range(0, len(unique), JOBS_PER_BATCH):
            batch = unique[start : start + JOBS_PER_BATCH]
            ids, documents, inputs, metadatas = [], [], [], []
            for job in batch:
                for i, chunk in enumerate(chunk_text(job.description)):
                    ids.append(f"{job.job_id}::{i}")
                    documents.append(chunk)
                    inputs.append(f"{job.title}\n{chunk}")  # every passage carries the role
                    meta = {"job_id": job.job_id, "chunk": i}
                    if i == 0:  # the full posting lives on the first passage
                        data = job.model_dump(exclude={"job_id"})
                        data["required_skills"] = json.dumps(data["required_skills"])  # metadata is flat
                        meta |= data
                        meta["skills_key"] = skills_keys.get(job.job_id, "")  # "" = not from the LLM
                    metadatas.append(meta)
            # Delete first so a shortened description leaves no stale passages behind.
            self._collection.delete(where={"job_id": {"$in": [j.job_id for j in batch]}})
            self._collection.add(ids=ids, embeddings=self._embed(inputs), documents=documents, metadatas=metadatas)
        return len(unique)

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Unit vectors for `texts` from this index's model. Runs locally; nothing is stored."""
        return self._embed(texts)

    def stored_skills(self) -> dict[str, list[RequiredSkill]]:
        """Skills the LLM extracted for jobs in the index, by request key. Jobs whose skills came
        from keywords, or from an index built before keys were stored, are left out."""
        firsts = self._collection.get(where={"chunk": 0}, include=["metadatas"])
        return {
            meta["skills_key"]: [RequiredSkill(**s) for s in json.loads(meta.get("required_skills", "[]"))]
            for meta in firsts["metadatas"]
            if meta.get("skills_key")
        }

    def all_jobs(self) -> list[Job]:
        """Every job in the index, by job_id."""
        self._check_model()
        firsts = self._collection.get(where={"chunk": 0}, include=["metadatas"])
        return sorted((_to_job(meta) for meta in firsts["metadatas"]), key=lambda job: job.job_id)

    def search(self, resume_text: str, k: int = 8) -> list[RetrievedJob]:
        """The k jobs closest to the resume, best first.

        A job's similarity is its best (resume passage, job passage) pair.
        """
        self._check_model()
        passages = chunk_text(resume_text[:MAX_RESUME_CHARS])
        total = self._collection.count()
        if not passages or not total or k < 1:
            return []
        result = self._collection.query(
            query_embeddings=self._embed(passages),
            n_results=min(total, max(50, k * 10)),
            include=["metadatas", "distances"],
        )
        best: dict[str, float] = {}
        for metadatas, distances in zip(result["metadatas"], result["distances"]):
            for meta, distance in zip(metadatas, distances):
                job_id = meta["job_id"]
                best[job_id] = max(1.0 - distance, best.get(job_id, -1.0))
        top = sorted(best.items(), key=lambda item: (-item[1], item[0]))[:k]

        firsts = self._collection.get(ids=[f"{job_id}::0" for job_id, _ in top], include=["metadatas"])
        details = {m["job_id"]: m for m in firsts["metadatas"]}
        return [
            RetrievedJob(job=_to_job(details[job_id]), similarity=round(similarity, 4))
            for job_id, similarity in top
        ]


def _to_job(meta: dict) -> Job:
    data = {f: meta[f] for f in Job.model_fields if f != "required_skills"}
    # Indexes built before skills were stored have none; the analyzer then reads the posting itself.
    return Job(**data, required_skills=json.loads(meta.get("required_skills", "[]")))
