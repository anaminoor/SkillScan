"""FastAPI entrypoint: API routes plus static frontend.

POST /api/analyze takes a multipart form: `resume`, a PDF, DOCX or .txt file of up to
5 MB, and optionally `jd_text`, a pasted job description that is analysed alongside the
indexed jobs. It answers with JSON shaped like mock_data.json. A request that accepts
text/event-stream gets progress events as the analysis runs, then the result. A scan makes
no LLM call.

POST /api/rewrite takes JSON for one job and its 1-3 relevant bullets, as a scan returned
them, and answers with those bullets tailored for the job by the LLM: never the whole
resume. Nothing is stored.

At startup the job index is opened and the embedding model loaded, so the first
analysis does not wait for them.

Privacy: uploads are read in memory only. Logs, progress events and error responses
never contain resume text or bullets; the result returns the resume's own text and bullets
to the person who sent them, for the diff view.
"""
import asyncio
import json
import logging
import math
import time
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from functools import lru_cache

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles

from pydantic import ValidationError

from backend import clientip, config, llm, parser, pipeline, retriever, rewriter
from backend.clientip import client_ip
from backend.ratelimit import DailyCap, RateLimiter
from backend.schemas import RewriteRequest
from backend.uploads import UploadError, read_form

log = logging.getLogger(__name__)

PARSE_STATUS = {"unsupported_type": 415, "too_large": 413}  # any other problem with the file is 422
MAX_REWRITE_BYTES = 8 * 1024  # 3 bullets of 400 characters and their skills fit easily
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


# While a scan works without news (on a fraction of a CPU, embedding a long resume can take a
# minute), an SSE comment goes out this often, so neither the browser, which gives up after 60 s
# of silence, nor a proxy takes the quiet for a dropped connection. Clients ignore comments.
KEEPALIVE_SECONDS = 15.0
KEEPALIVE = ": still working\n\n"


async def _stream(events: AsyncIterator[pipeline.Event]) -> AsyncIterator[str]:
    yield _sse("step", {"message": "parsing resume... OK", "stage": "parse"})
    source = events.__aiter__()
    pending: asyncio.Future | None = None
    try:
        while True:
            # A task, not wait_for: a timeout must not cancel the analysis's own generator.
            pending = pending or asyncio.ensure_future(source.__anext__())
            done, _ = await asyncio.wait({pending}, timeout=KEEPALIVE_SECONDS)
            if not done:
                yield KEEPALIVE
                continue
            try:
                kind, data = pending.result()
            except StopAsyncIteration:
                return
            finally:
                pending = None
            yield _sse(kind, data.model_dump(mode="json") if kind == "result" else data)
    finally:
        if pending is not None and not pending.done():
            pending.cancel()


def create_app() -> FastAPI:
    _log_to_console()
    app = FastAPI(title="SkillScan", lifespan=_lifespan)
    if config.CORS_ORIGINS:
        app.add_middleware(CORSMiddleware, allow_origins=config.CORS_ORIGINS, allow_methods=["GET", "POST"],
                           allow_headers=["Content-Type", "Accept"])
    app.state.limiter = RateLimiter(config.RATE_LIMIT_PER_MINUTE)
    app.state.rewrite_limiter = RateLimiter(config.RATE_LIMIT_REWRITES_PER_MINUTE)
    app.state.rewrite_cap = DailyCap(config.REWRITES_PER_DAY)

    @app.middleware("http")
    async def revalidate_frontend(request: Request, call_next):
        """Pages and scripts are checked with the server on each load (cheap, by ETag), so after
        an update a browser never runs a cached script with a newer page."""
        response = await call_next(request)
        if not request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-cache")
        return response

    @app.get("/api/health")
    def health() -> dict:
        return {"status": "ok"}

    if config.CLIENT_IP_CHECK:
        @app.get("/api/client-ip")
        def client_ip_check(request: Request) -> dict:
            """For checking TRUSTED_PROXY_HOPS once deployed: the caller's own addresses, never logged."""
            return clientip.explain(request)

    @app.get("/api/provider")
    def provider() -> dict:
        """Which LLM provider gets resume text, so privacy notices name the one in use. No keys."""
        name = llm.provider_label()
        return {"provider": config.LLM_PROVIDER, "name": name, "model": llm.model_name(), "sends_resume": name is not None}

    @app.get("/api/jobs")
    def jobs():
        """Every indexed job, for browsing: no descriptions, and nothing from any resume."""
        try:
            listed = job_index().all_jobs()
        except Exception as e:
            log.error("the job index could not be opened (%s)", type(e).__name__)
            return error(503, "index_unavailable", "The job index is unavailable right now. Try again later.")
        return {
            "count": len(listed),
            "jobs": [job.model_dump(include={"job_id", "title", "company", "location", "required_skills"})
                     for job in listed],
        }

    @app.get("/api/mock")
    def mock() -> dict:
        """Serve mock_data.json so the UI can run with no key and no job index."""
        return json.loads((config.ROOT / "mock_data.json").read_text(encoding="utf-8"))

    @app.post("/api/analyze")
    async def analyze(request: Request):
        wait = request.app.state.limiter.check(client_ip(request))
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
        return error(504 if data["code"] == "timeout" else 500, data["code"], data["error"])

    @app.post("/api/rewrite")
    async def rewrite(request: Request):
        wait = request.app.state.rewrite_limiter.check(client_ip(request))
        if wait:
            seconds = max(1, math.ceil(wait))
            return error(429, "rate_limited", f"Too many rewrites from your address. Try again in {seconds} seconds.",
                         {"Retry-After": str(seconds)})
        if "application/json" not in request.headers.get("content-type", ""):
            return error(415, "bad_request", "Send the job and its bullets as JSON.")
        body = await request.body()
        if len(body) > MAX_REWRITE_BYTES:
            return error(413, "too_large", "Send at most 3 bullets of up to 400 characters each.")
        try:
            job = RewriteRequest.model_validate_json(body)
        except ValidationError as e:
            # Field paths only: pydantic's own message would quote the bullets.
            fields = sorted({".".join(map(str, err["loc"])) or "body" for err in e.errors()})
            return error(422, "bad_request", f"The request is not valid ({', '.join(fields)}).")

        who = llm.provider_label() or "The AI"
        cap = request.app.state.rewrite_cap
        until_reset = cap.take()
        if until_reset:
            log.info("rewrite refused: the daily cap of %d is reached", cap.limit)
            hours = max(1, math.ceil(until_reset / 3600))
            return error(429, "daily_cap",
                         f"Today's AI rewrites are used up: this server allows {cap.limit} a day, to stay within "
                         f"{who}'s free limit. Scanning still works. Tailoring is back in about {hours} "
                         f"{'hour' if hours == 1 else 'hours'} (at 00:00 UTC).",
                         {"Retry-After": str(math.ceil(until_reset))})
        started = time.monotonic()
        usage: dict = {}

        def tailor():
            with llm.budget(config.REWRITE_DEADLINE_SECONDS), llm.metering(usage):
                return rewriter.tailor(job.job_id, job.title, job.skills,
                                       [(b.text, b.project_skills) for b in job.bullets])

        try:
            bullets = await asyncio.to_thread(tailor)
        except Exception as e:
            if not usage.get("sent"):
                cap.give_back()  # nothing was sent to the LLM, so none of today's allowance was used
            if not isinstance(e, rewriter.Unavailable):
                log.error("rewrite failed (%s)", type(e).__name__)
                return error(500, "internal", "Something went wrong while rewording. Try again.")
            log.info("rewrite unavailable in %.1fs (%s): %d requests", time.monotonic() - started,
                     "rate-limited" if e.rate_limited else "unavailable", usage.get("requests", 0))
            if e.rate_limited:
                return error(503, "llm_busy", f"{who} is at its rate limit. Try again in a minute.")
            return error(503, "llm_unavailable", f"{who} could not reword your bullets right now. Try again later.")
        log.info("rewrite done in %.1fs: %d bullets, %d reworded; %d LLM requests, %d prompt and %d answer tokens",
                 time.monotonic() - started, len(bullets), sum(b.status == "reworded" for b in bullets),
                 usage.get("requests", 0), usage.get("prompt_tokens", 0), usage.get("completion_tokens", 0))
        return {"job_id": job.job_id, "bullets": [b.model_dump(mode="json") for b in bullets]}

    # Mounted last so /api routes take precedence.
    if config.FRONTEND_DIR.exists():
        app.mount("/", StaticFiles(directory=config.FRONTEND_DIR, html=True), name="frontend")
    return app


app = create_app()
