"""One analysis for the API: run in a worker thread against a deadline, reporting progress.

The LLM gets the deadline minus a reserve. Once that is spent, LLM calls fail at once and
the analysis finishes on its keyword fallbacks. If it is still not done by the deadline
itself (a request that ignored its timeout, say), it is left to finish on its own and a
second run without the LLM answers instead.

Progress messages are fixed text, counts, and provider or model names: none holds resume
text. Errors are logged by exception type only, since a message could quote the resume.
"""
import asyncio
import contextvars
import logging
import time
from collections.abc import AsyncIterator, Callable, Iterator
from concurrent.futures import Future, ThreadPoolExecutor

from backend import analyzer, config, job_skills, llm, retriever
from backend.schemas import AnalysisResult, Job, Notice

log = logging.getLogger(__name__)

LLM_RESERVE = 15.0  # seconds before the deadline that the LLM's budget ends
NO_LLM_LIMIT = 30.0  # seconds for the run without the LLM after a missed deadline
PASTED_JOB_ID = "pasted"
MAX_TITLE_CHARS = 80

DEADLINE = Notice(code="deadline", message="The AI took too long to answer, so the analysis finished without it. "
                                           "Try again in a few minutes.")
FALLBACK_MODEL = Notice(code="fallback_model", message="An AI model was busy, so a fallback model was tried.")
FAILED = {"code": "internal", "error": "Something went wrong during the analysis. Try again."}

# ("step", {"message": str, "stage": str, "count": int}) (stage and count when known),
# ("notice", {"message": str}), ("result", AnalysisResult) or ("error", dict)
Event = tuple[str, object]
Step = Callable[..., None]  # step(message, stage=None, count=None)


def pasted_job(jd_text: str) -> Job:
    """A pasted job description as a job, its first line as the title if it looks like one."""
    first = jd_text.strip().splitlines()[0].strip()
    title = first if len(first) <= MAX_TITLE_CHARS else "Pasted job description"
    found = job_skills.extract(title, jd_text)
    return Job(job_id=PASTED_JOB_ID, title=title, company="Pasted job description", description=jd_text,
               required_skills=found.skills)


def _read_pasted(jd_text: str, step: Step) -> Job:
    job = pasted_job(jd_text)
    step(f"reading the pasted job description... {len(job.required_skills)} skills found", "pasted",
         len(job.required_skills))
    return job


def _when_read(reading: Future) -> Iterator[Job]:
    yield reading.result()


def _analyze(resume_text: str, jd_text: str, index: retriever.JobIndex, seconds: float,
             step: Step, on_llm: Callable[[llm.Event], None], usage: dict | None = None) -> AnalysisResult:
    with llm.listening(on_llm), llm.budget(seconds), llm.metering({} if usage is None else usage):
        if not jd_text:
            return analyzer.analyze(resume_text, index=index, progress=step)
        # The pasted job's skills are read while the resume's are: two LLM calls at once rather
        # than one after the other. The copied context carries the same budget and listener.
        with ThreadPoolExecutor(max_workers=1) as pool:
            reading = pool.submit(contextvars.copy_context().run, _read_pasted, jd_text, step)
            return analyzer.analyze(resume_text, index=index, progress=step, extra_jobs=_when_read(reading))


def _quietly(future: asyncio.Future) -> None:
    """Collect a left-behind run's outcome, so its error is never logged with its message."""
    if not future.cancelled() and future.exception() is not None:
        log.warning("an analysis left behind at its deadline failed (%s)", type(future.exception()).__name__)


async def run(resume_text: str, jd_text: str, index: retriever.JobIndex,
              deadline: float | None = None) -> AsyncIterator[Event]:
    """Progress events while the analysis runs, then ("result", AnalysisResult) or ("error", {...})."""
    seconds = config.ANALYZE_DEADLINE_SECONDS if deadline is None else deadline
    loop = asyncio.get_running_loop()
    queue: asyncio.Queue[Event] = asyncio.Queue()
    seen: set[str] = set()  # kinds of LLM event so far
    open_ = [True]  # False once nobody reads the queue any more
    started = time.monotonic()
    usage: dict = {}  # provider requests and tokens, counts only

    def put(kind: str, message: str, stage: str | None = None, count: int | None = None) -> None:
        data: dict = {"message": message}
        if stage:
            data["stage"] = stage
        if count is not None:
            data["count"] = count
        if open_[0]:
            try:
                loop.call_soon_threadsafe(queue.put_nowait, (kind, data))
            except RuntimeError:  # the loop has closed
                pass

    def on_llm(event: llm.Event) -> None:
        if event.kind not in seen or event.kind == "retry":
            put("notice", event.message)
        seen.add(event.kind)

    work = asyncio.ensure_future(asyncio.to_thread(
        _analyze, resume_text, jd_text, index, max(0.0, seconds - LLM_RESERVE), lambda m, stage=None, count=None: put("step", m, stage, count), on_llm, usage))
    end = loop.time() + seconds
    getter: asyncio.Future | None = None
    try:
        while not work.done() and (remaining := end - loop.time()) > 0:
            getter = getter or asyncio.ensure_future(queue.get())
            done, _ = await asyncio.wait({getter, work}, timeout=remaining, return_when=asyncio.FIRST_COMPLETED)
            if getter in done:
                yield getter.result()
                getter = None
        if getter is not None and getter.done():
            yield getter.result()
            getter = None
        while not queue.empty():
            yield queue.get_nowait()
    finally:
        open_[0] = False
        if getter is not None:
            getter.cancel()

    notices = []
    if work.done():
        try:
            result = work.result()
        except Exception as e:
            log.error("analysis failed (%s)", type(e).__name__)
            yield "error", FAILED
            return
        if "out_of_time" in seen:
            notices.append(DEADLINE)
        if "fallback" in seen:
            notices.append(FALLBACK_MODEL)
    else:
        work.add_done_callback(_quietly)
        yield "notice", {"message": "time limit reached: finishing without the AI..."}
        try:
            result = await asyncio.wait_for(asyncio.to_thread(
                _analyze, resume_text, jd_text, index, 0.0, lambda *_: None, lambda e: None), NO_LLM_LIMIT)
        except Exception as e:
            log.error("analysis without the AI failed (%s)", type(e).__name__)
            yield "error", FAILED
            return
        notices.append(DEADLINE)
    result.notices = notices + result.notices
    log.info("analysis done in %.1fs: %d matches; %d LLM requests, %d prompt and %d answer tokens; notices: %s",
             time.monotonic() - started, len(result.matches), usage.get("requests", 0), usage.get("prompt_tokens", 0),
             usage.get("completion_tokens", 0), ", ".join(n.code for n in result.notices) or "none")
    yield "result", result
