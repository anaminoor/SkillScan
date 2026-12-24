"""Job retrieval: index job descriptions in ChromaDB and rank them against a resume.

Privacy: only job text is stored. Resume text is embedded locally, used as a
query vector and dropped; it is never added to the index, written or logged.

The embedding model reads only the first 256 tokens of its input and silently
ignores the rest, so both resumes and job descriptions are split into passages.

Phrases that say the resume's owner lacks a skill ("no experience with React")
are blanked before anything is embedded or matched (proficiency.without_negated).

search() can rank by embeddings alone or by a hybrid: reciprocal rank fusion of
the embedding ranking and a keyword ranking (overlap of taxonomy skills).
"""
import json
import math
import os
from collections.abc import Callable
from functools import lru_cache

from backend import config, proficiency, skills
from backend.schemas import Job, RequiredSkill, RetrievedJob

COLLECTION = "jobs"
CHUNK_CHARS = 380  # about 240 tokens for the densest skill lists, under the model's 256
MAX_RESUME_CHARS = 30_000
JOBS_PER_BATCH = 100
EMBEDDING, HYBRID = "embedding", "hybrid"
# What search() uses unless told otherwise. HYBRID since the Phase 10 eval: mean Recall@10 0.894
# against 0.827 for embeddings alone (eval/results/negation_hybrid.txt).
METHOD = HYBRID
RRF_K = 60  # the usual constant for reciprocal rank fusion; not tuned on the eval set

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


def resume_query(resume_text: str) -> str:
    """The resume text that retrieval reads: capped, with negated skill phrases blanked."""
    return proficiency.without_negated(resume_text[:MAX_RESUME_CHARS])


def keyword_overlap(have: set[str], want: set[str]) -> float:
    """Cosine overlap of two skill sets: shared / sqrt(|have| * |want|); 0 if either is empty."""
    if not have or not want:
        return 0.0
    return len(have & want) / math.sqrt(len(have) * len(want))


def job_keywords(job: Job) -> frozenset[str]:
    """Taxonomy skills named in a posting's title and description."""
    return frozenset(skills.match_skills(f"{job.title}\n{job.description}"))


def ranks(scores: dict[str, float], ties_share: bool = False) -> dict[str, int]:
    """1-based ranks, highest score first. Ties go by job_id, or share the best rank if `ties_share`.
    Jobs scoring 0 or less are left out when `ties_share` (no keyword overlap is no evidence)."""
    order = sorted(scores, key=lambda job_id: (-scores[job_id], job_id))
    if not ties_share:
        return {job_id: rank for rank, job_id in enumerate(order, 1)}
    out: dict[str, int] = {}
    for position, job_id in enumerate(order, 1):
        if scores[job_id] <= 0:
            break
        previous = order[position - 2] if position > 1 else None
        same = previous is not None and scores[previous] == scores[job_id]
        out[job_id] = out[previous] if same else position
    return out


def reciprocal_rank_fusion(rankings: list[dict[str, int]], k: int = RRF_K) -> dict[str, float]:
    """Sum of 1 / (k + rank) over the rankings that rank each job, equal weights."""
    fused: dict[str, float] = {}
    for ranking in rankings:
        for job_id, rank in ranking.items():
            fused[job_id] = fused.get(job_id, 0.0) + 1.0 / (k + rank)
    return fused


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
        self._keywords: dict[str, frozenset[str]] | None = None  # job_id -> skills, built on first use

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
        self._keywords = None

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
        self._keywords = None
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

    def skills_keys(self) -> dict[str, str]:
        """{job_id: key of the LLM request its stored skills came from}, "" for keyword skills."""
        firsts = self._collection.get(where={"chunk": 0}, include=["metadatas"])
        return {meta["job_id"]: meta.get("skills_key", "") for meta in firsts["metadatas"]}

    def all_jobs(self) -> list[Job]:
        """Every job in the index, once each, by job_id. Needs no embedding, so it works whatever
        model the index was built with."""
        firsts = self._collection.get(where={"chunk": 0}, include=["metadatas"])
        return sorted((_to_job(meta) for meta in firsts["metadatas"]), key=lambda job: job.job_id)

    def _job_keywords(self) -> dict[str, frozenset[str]]:
        if self._keywords is None:
            firsts = self._collection.get(where={"chunk": 0}, include=["metadatas"])
            self._keywords = {m["job_id"]: job_keywords(_to_job(m)) for m in firsts["metadatas"]}
        return self._keywords

    def keyword_scores(self, resume_text: str) -> dict[str, float]:
        """keyword_overlap() of the resume's taxonomy skills with every indexed job's. Runs locally."""
        have = set(skills.match_skills(resume_query(resume_text)))
        return {job_id: keyword_overlap(have, want) for job_id, want in self._job_keywords().items()}

    def _similarities(self, passages: list[str], k: int) -> dict[str, float]:
        """Each candidate job's best (resume passage, job passage) cosine similarity."""
        result = self._collection.query(
            query_embeddings=self._embed(passages),
            n_results=min(self._collection.count(), max(50, k * 10)),
            include=["metadatas", "distances"],
        )
        best: dict[str, float] = {}
        for metadatas, distances in zip(result["metadatas"], result["distances"]):
            for meta, distance in zip(metadatas, distances):
                job_id = meta["job_id"]
                best[job_id] = max(1.0 - distance, best.get(job_id, -1.0))
        return best

    def search(self, resume_text: str, k: int = 8, method: str | None = None) -> list[RetrievedJob]:
        """The k jobs closest to the resume, best first.

        A job's similarity is its best (resume passage, job passage) pair. With method
        HYBRID the order is reciprocal rank fusion of that ranking and the keyword
        ranking (keyword_scores); similarity is still the embedding one (0 for a job
        only the keywords found).
        """
        self._check_model()
        method = method or METHOD
        if method not in (EMBEDDING, HYBRID):
            raise ValueError(f"unknown retrieval method {method!r}")
        passages = chunk_text(resume_query(resume_text))
        if not passages or not self._collection.count() or k < 1:
            return []
        similarity = self._similarities(passages, k)
        if method == HYBRID:
            embedding_ranks = ranks(similarity)
            fused = reciprocal_rank_fusion([embedding_ranks, ranks(self.keyword_scores(resume_text), ties_share=True)])
            # Ties (rare) keep the embedding order; jobs only the keywords found come after those it ranked.
            unranked = len(embedding_ranks) + 1
            order = sorted(fused, key=lambda j: (-fused[j], embedding_ranks.get(j, unranked), j))
        else:
            order = sorted(similarity, key=lambda j: (-similarity[j], j))
        top = order[:k]

        firsts = self._collection.get(ids=[f"{job_id}::0" for job_id in top], include=["metadatas"])
        details = {m["job_id"]: m for m in firsts["metadatas"]}
        return [
            RetrievedJob(job=_to_job(details[job_id]), similarity=round(similarity.get(job_id, 0.0), 4))
            for job_id in top
        ]


def _to_job(meta: dict) -> Job:
    data = {f: meta[f] for f in Job.model_fields if f != "required_skills"}
    # Indexes built before skills were stored have none; the analyzer then reads the posting itself.
    return Job(**data, required_skills=json.loads(meta.get("required_skills", "[]")))
