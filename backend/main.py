"""FastAPI entrypoint: API routes plus static frontend.

POST /api/analyze takes a multipart form: `resume`, a PDF, DOCX or .txt file of up to
5 MB, and optionally `jd_text`, a pasted job description that is analysed alongside the
indexed jobs. It answers with JSON shaped like mock_data.json. A request that accepts
text/event-stream gets progress events as the analysis runs, then the result.

At startup the job index is opened and the embedding model loaded, so the first
analysis does not wait for them.

GET /api/status and GET /api/jobs describe the backend and the indexed jobs; they hold
no resume data and no keys.

Privacy: uploads are read in memory only. Logs, progress events and error responses
never contain resume text; the result returns the resume's own text and bullets to the
person who sent them, for the diff view.
"""
import asyncio
import json
import logging
import math
import mimetypes
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from backend import __version__, config, llm, parser, pipeline, retriever
from backend.ratelimit import RateLimiter
from backend.uploads import UploadError, read_form

log = logging.getLogger(__name__)

# Windows takes MIME types from the registry, which can be wrong: an <img> shows an SVG only as image/svg+xml.
mimetypes.add_type("image/svg+xml", ".svg")
mimetypes.add_type("text/javascript", ".js")

PARSE_STATUS = {"unsupported_type": 415, "too_large": 413}  # any other problem with the file is 422
NO_RESUME = ('Upload your resume (PDF, DOCX or .txt) in the "resume" field. '
             "A pasted job description is analysed against it.")


def error(status: int, code: str, message: str, headers: dict | None = None) -> JSONResponse:
    """A friendly error: {"error": message for people, "code": for clients}."""
    return JSONResponse({"error": message, "code": code}, status_code=status, headers=headers)


@lru_cache(maxsize=1)
def job_index() -> retriever.JobIndex:
    return retriever.JobIndex()


def _warm_up() -> str:
    """Open the job index and load the embedding model; say what was loaded."""
    index = job_index()
    index.embed(["warm up"])  # loads the embedding model, whatever state the index is in
    try:
        jobs = index.check()
    except retriever.IndexMismatch:
        log.error("the job index was built with another embedding model: rebuild it with seed_jobs.py")
        return "embedding model; the job index needs rebuilding"
    if jobs:
        index.search("warm up", k=1)  # and the index's search structures
    return f"embedding model and a job index of {jobs} jobs"


@asynccontextmanager
async def _lifespan(app: FastAPI):
    started = time.monotonic()
    try:
        loaded = await asyncio.to_thread(_warm_up)
        log.info("startup took %.1fs: loaded the %s", time.monotonic() - started, loaded)
    except Exception as e:
        log.warning("startup took %.1fs, but warming up failed (%s): the first analysis will load what it needs",
                    time.monotonic() - started, type(e).__name__)
    yield


def _log_to_console() -> None:
    """Under uvicorn, show this app's own log lines next to uvicorn's. Elsewhere (tests, other
    servers) logging is left as it was set up."""
    logger = logging.getLogger("backend")
    if logging.getLogger("uvicorn").handlers and not logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s: %(message)s"))
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)


def _sse(kind: str, data: object) -> str:
    return f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False)}\n\n"


async def _stream(events: AsyncIterator[pipeline.Event]) -> AsyncIterator[str]:
    yield _sse("step", {"message": "parsing resume... OK"})
    async for kind, data in events:
        yield _sse(kind, data.model_dump(mode="json") if kind == "result" else data)


def create_app() -> FastAPI:
    _log_to_console()
    app = FastAPI(title="SkillScan", version=__version__, lifespan=_lifespan)
    if config.CORS_ORIGINS:
        app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["GET", "POST"],
                           allow_headers=["Content-Type", "Accept"])
    app.state.limiter = RateLimiter(config.RATE_LIMIT_PER_MINUTE)

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok"}

    @app.get("/api/status")
    def status() -> dict:
        """What the UI's status bar shows. Model names only: never a key, never resume data."""
        jobs, index = 0, "ok"
        try:
            jobs = job_index().check()
        except retriever.IndexMismatch:
            index = "needs_rebuild"
        except Exception as e:
            log.warning("the job index could not be opened (%s)", type(e).__name__)
            index = "unavailable"
        return {
            "status": "ok",
            "version": __version__,
            "jobs_indexed": jobs,
            "index": index,
            "provider": config.LLM_PROVIDER,
            "models": llm.model_names(),
            "embedding_model": config.EMBEDDING_MODEL,
        }

    @app.get("/api/jobs")
    def jobs():
        """Every indexed job for browsing: no descriptions, and nothing from any resume."""
        try:
            listed = job_index().all_jobs()
        except retriever.IndexMismatch:
            log.error("the job index was built with another embedding model: rebuild it with seed_jobs.py")
            return error(503, "index_unavailable", "The job index is unavailable right now. Try again later.")
        except Exception as e:
            log.error("the job index could not be opened (%s)", type(e).__name__)
            return error(503, "index_unavailable", "The job index is unavailable right now. Try again later.")
        return {
            "count": len(listed),
            "jobs": [job.model_dump(include={"job_id", "title", "company", "location", "required_skills"}) for job in listed],
        }

    @app.get("/api/mock")
    def mock() -> dict:
        """Serve mock_data.json so the UI can run with no key and no job index."""
        return json.loads((config.ROOT / "mock_data.json").read_text(encoding="utf-8"))

    @app.post("/api/analyze")
    async def analyze(request: Request):
        wait = request.app.state.limiter.check(request.client.host if request.client else "unknown")
        if wait:
            seconds = max(1, math.ceil(wait))
            return error(429, "rate_limited", f"Too many analyses from your address. Try again in {seconds} seconds.",
                         {"Retry-After": str(seconds)})
        try:
            form = await read_form(request)
            if form.data is None:
                raise UploadError(NO_RESUME, "resume_required", 400)
            text = parser.extract_text(form.data, form.filename)
        except UploadError as e:
            return error(e.status, e.code, str(e))
        except parser.ParseError as e:
            return error(PARSE_STATUS.get(e.code, 422), e.code, str(e))

        try:
            index = job_index()
            jobs = index.check()
        except retriever.IndexMismatch:
            log.error("the job index was built with another embedding model: rebuild it with seed_jobs.py")
            return error(503, "index_unavailable", "The job index is unavailable right now. Try again later.")
        except Exception as e:
            log.error("the job index could not be opened (%s)", type(e).__name__)
            return error(503, "index_unavailable", "The job index is unavailable right now. Try again later.")
        if not jobs and not form.jd_text:
            return error(503, "no_jobs", "No jobs are indexed yet. Paste a job description to analyse against it.")

        events = pipeline.run(text, form.jd_text, index)
        if "text/event-stream" in request.headers.get("accept", ""):
            return StreamingResponse(_stream(events), media_type="text/event-stream",
                                     headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
        final: tuple[str, object] = ("error", pipeline.FAILED)
        async for kind, data in events:  # to the end, so the run tidies up after itself
            if kind in ("result", "error"):
                final = (kind, data)
        kind, data = final
        if kind == "result":
            return JSONResponse(data.model_dump(mode="json"))
        return error(500, data["code"], data["error"])

    # Mounted last so /api routes take precedence.
    if config.FRONTEND_DIR.exists():
        app.mount("/", StaticFiles(directory=config.FRONTEND_DIR, html=True), name="frontend")
    return app


app = create_app()
