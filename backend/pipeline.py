"""One analysis for the API: run in a worker thread against a deadline, reporting progress.

A scan makes no LLM call (bullets are tailored later, one job at a time, by POST
/api/rewrite), so it is quick; the deadline only guards against something stuck.

Progress messages are fixed text and counts: none holds resume text. Errors are logged
by exception type only, since a message could quote the resume.
"""
import asyncio
import logging
import time
from collections.abc import AsyncIterator, Callable

from backend import analyzer, config, job_skills, retriever
from backend.schemas import AnalysisResult, Job

log = logging.getLogger(__name__)

PASTED_JOB_ID = "pasted"
MAX_TITLE_CHARS = 80

FAILED = {"code": "internal", "error": "Something went wrong during the analysis. Try again."}
TIMED_OUT = {"code": "timeout", "error": "The analysis took too long. Try again in a minute."}

# ("step", {"message": str, "stage": str, "count": int}) (stage and count when known),
# ("result", AnalysisResult) or ("error", dict)
Event = tuple[str, object]
Step = Callable[..., None]  # step(message, stage=None, count=None)


def pasted_job(jd_text: str) -> Job:
    """A pasted job description as a job, its first line as the title if it looks like one, its
    skills found by the taxonomy (no LLM)."""
    first = jd_text.strip().splitlines()[0].strip()
    title = first if len(first) <= MAX_TITLE_CHARS else "Pasted job description"
    found = job_skills.extract(title, jd_text, use_llm=False)
    return Job(job_id=PASTED_JOB_ID, title=title, company="Pasted job description", description=jd_text,
               required_skills=found.skills)


def _analyze(resume_text: str, jd_text: str, index: retriever.JobIndex, step: Step) -> AnalysisResult:
    extra = []
    if jd_text:
        job = pasted_job(jd_text)
        step(f"reading the pasted job description... {len(job.required_skills)} skills found", "pasted",
             len(job.required_skills))
        extra.append(job)
    return analyzer.analyze(resume_text, index=index, progress=step, extra_jobs=extra)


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
    open_ = [True]  # False once nobody reads the queue any more
    started = time.monotonic()

    def put(message: str, stage: str | None = None, count: int | None = None) -> None:
        data: dict = {"message": message}
        if stage:
            data["stage"] = stage
        if count is not None:
            data["count"] = count
        if open_[0]:
            try:
                loop.call_soon_threadsafe(queue.put_nowait, ("step", data))
            except RuntimeError:  # the loop has closed
                pass

    work = asyncio.ensure_future(asyncio.to_thread(_analyze, resume_text, jd_text, index, put))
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

    if not work.done():
        work.add_done_callback(_quietly)
        log.error("analysis passed its deadline of %.0fs", seconds)
        yield "error", TIMED_OUT
        return
    try:
        result = work.result()
    except Exception as e:
        log.error("analysis failed (%s)", type(e).__name__)
        yield "error", FAILED
        return
    log.info("analysis done in %.2fs: %d matches", time.monotonic() - started, len(result.matches))
    yield "result", result
