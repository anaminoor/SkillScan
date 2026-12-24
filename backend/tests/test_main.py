from fastapi.testclient import TestClient

from backend.main import app

client = TestClient(app)


def test_health():
    r = client.get("/api/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_mock_matches_design_format():
    data = client.get("/api/mock").json()
    assert data["resume_skills"]
    m = data["matches"][0]
    for key in ("job_id", "title", "company", "score", "matched_skills", "missing_skills", "bullets"):
        assert key in m
    assert 0 <= m["score"] <= 100


def test_mock_has_varied_scores_and_valid_importance():
    matches = client.get("/api/mock").json()["matches"]
    scores = [m["score"] for m in matches]
    assert 6 <= len(matches) <= 8
    assert min(scores) <= 35 and max(scores) >= 90
    assert any(len(m["missing_skills"]) >= 5 for m in matches)
    for m in matches:
        for g in m["missing_skills"]:
            assert g["importance"] in {"high", "medium", "low"}


def test_frontend_assets_are_served():
    import re

    html = client.get("/").text
    assert "SKILLSCAN" in html.upper()
    for path in re.findall(r'(?:src|href)="((?:js|css|vendor|assets)/[^"]+)"', html):
        assert client.get("/" + path).status_code == 200, path


def test_mock_diff_phrases_exist_in_texts():
    """The diff view highlights by phrase, so every phrase must occur in its text."""
    data = client.get("/api/mock").json()
    resume = data["resume_text"].lower()
    assert resume
    for m in data["matches"]:
        jd = m["jd_text"].lower()
        for pair in m["diff"]["matched"]:
            assert pair["resume"].lower() in resume, (m["job_id"], pair)
            assert pair["jd"].lower() in jd, (m["job_id"], pair)
        for phrase in m["diff"]["missing"]:
            assert phrase.lower() in jd, (m["job_id"], phrase)
        # every missing skill is underlined on the JD side
        missing = {p.lower() for p in m["diff"]["missing"]}
        assert {g["skill"].lower() for g in m["missing_skills"]} <= missing, m["job_id"]


def test_mock_bullets_reword_existing_resume_lines():
    data = client.get("/api/mock").json()
    resume = data["resume_text"]
    for m in data["matches"]:
        for b in m["bullets"]:
            assert b["original"] in resume, b["original"]


_FUNCTION_WORDS = {"a", "an", "the", "using", "with", "in", "of", "for", "and", "it", "on"}


def _words(text: str) -> set[str]:
    import re

    return set(re.findall(r"[a-z0-9][a-z0-9+#]*", text.lower()))


def test_mock_bullets_introduce_no_new_technical_terms():
    data = client.get("/api/mock").json()
    vocab = {s.lower() for s in data["resume_skills"]}
    for m in data["matches"]:
        vocab |= {s.lower() for s in m["matched_skills"]}
        vocab |= {g["skill"].lower() for g in m["missing_skills"]}
    for m in data["matches"]:
        for b in m["bullets"]:
            new_terms = _words(b["suggested"]) - _words(b["original"])
            assert not (new_terms & vocab), (b["suggested"], new_terms & vocab)


def test_mock_bullets_only_reword_original_wording():
    """New words (e.g. 'developed', 'trained') can imply more than the original says."""
    data = client.get("/api/mock").json()
    for m in data["matches"]:
        for b in m["bullets"]:
            assert (b["suggested"] != b["original"]) == (b["status"] == "reworded")
            added = _words(b["suggested"]) - _words(b["original"]) - _FUNCTION_WORDS
            assert not added, (b["original"], b["suggested"], added)


# ---------------------------------------------------------------- POST /api/analyze

import io  # noqa: E402
import json  # noqa: E402
import logging  # noqa: E402
import re  # noqa: E402
import tempfile  # noqa: E402
import threading  # noqa: E402
import time  # noqa: E402

import pytest  # noqa: E402

from backend import config, llm, main, parser, pipeline, retriever, uploads  # noqa: E402
from backend.ratelimit import RateLimiter  # noqa: E402
from backend.schemas import Advice, Job, RequiredSkill, ResumeProfile  # noqa: E402
from backend.tests.fakes import fake_embed  # noqa: E402

SECRET = "quokka4417private"
RESUME = f"""Sam Sample {SECRET}
sam.sample@example.com

SKILLS
Python, PyTorch, SQL

PROJECTS
Image Classifier (PyTorch)
- Built an image classifier using PyTorch to sort leaf photos
- Cleaned sales data with SQL for a class project
"""
CLASSIFIER = "Built an image classifier using PyTorch to sort leaf photos"
REWORDED = "Built a PyTorch image classifier to sort leaf photos"
JD = "Backend Developer\nWe build APIs with Python, FastAPI and Docker."


def need(*pairs: str) -> list[RequiredSkill]:
    return [RequiredSkill(skill=p.split(":")[0], importance=p.split(":")[1]) for p in pairs]


@pytest.fixture(autouse=True)
def api_settings(monkeypatch):
    """A generous rate limit and the default deadline, whatever .env says."""
    limiter, main.app.state.limiter = main.app.state.limiter, RateLimiter(1000)
    monkeypatch.setattr(config, "ANALYZE_DEADLINE_SECONDS", 90.0)
    yield
    main.app.state.limiter = limiter


@pytest.fixture
def index(monkeypatch):
    idx = retriever.JobIndex()
    idx.add([
        Job(job_id="fits", title="Research engineer", company="B", description="Python, PyTorch and Docker.",
            required_skills=need("Python:high", "PyTorch:high", "Docker:low")),
        Job(job_id="data", title="Data analyst", company="C", description="SQL and Excel reporting.",
            required_skills=need("SQL:high", "Excel:medium")),
    ])
    monkeypatch.setattr(main, "job_index", lambda: idx)
    return idx


def llm_answers():
    llm.set_mock_response(ResumeProfile, {"skills": ["Python", "PyTorch", "SQL"]})
    llm.set_mock_response(Advice, {"rewrites": [{"job_id": "fits", "bullet_id": 1, "suggested": REWORDED}],
                                   "tips": [{"skill": "Docker", "suggestion": "Containerize one project."}]})


def upload(text: str | bytes = RESUME, name: str = "resume.txt", jd: str | None = None) -> dict:
    files = {"resume": (name, text.encode() if isinstance(text, str) else text, "application/octet-stream")}
    if jd is not None:
        files["jd_text"] = (None, jd)
    return files


def analyze(files=None, stream: bool = False, **kwargs):
    headers = {"Accept": "text/event-stream"} if stream else {}
    return client.post("/api/analyze", files=files, headers=headers, **kwargs)


def events(response) -> list[tuple[str, dict]]:
    assert response.headers["content-type"].startswith("text/event-stream")
    found = []
    for block in response.text.strip().split("\n\n"):
        kind = re.search(r"^event: (.+)$", block, re.M).group(1)
        found.append((kind, json.loads(re.search(r"^data: (.+)$", block, re.M).group(1))))
    return found


def codes(result: dict) -> list[str]:
    return [n["code"] for n in result["notices"]]


def test_analyze_returns_json_shaped_like_the_mock_data(index):
    llm_answers()
    r = analyze(upload())
    assert r.status_code == 200
    result, mock_data = r.json(), client.get("/api/mock").json()
    assert set(result) == set(mock_data)
    assert set(result["matches"][0]) == set(mock_data["matches"][0])
    assert [m["job_id"] for m in result["matches"]] == ["fits", "data"]
    fits = result["matches"][0]
    assert fits["score"] == 86 and fits["missing_skills"][0]["suggestion"] == "Containerize one project."
    assert fits["bullets"][0] == {"original": CLASSIFIER, "suggested": REWORDED, "status": "reworded",
                                  "reason": "Reworded for a job that asks for PyTorch."}
    assert result["notices"] == []


def test_a_pasted_job_description_is_analysed_alongside_the_indexed_jobs(index):
    llm_answers()
    result = analyze(upload(jd=JD)).json()
    pasted = next(m for m in result["matches"] if m["job_id"] == pipeline.PASTED_JOB_ID)
    assert pasted["title"] == "Backend Developer" and "Python" in pasted["matched_skills"]
    assert {"FastAPI", "Docker"} <= {g["skill"] for g in pasted["missing_skills"]}
    assert {m["job_id"] for m in result["matches"]} == {"pasted", "fits", "data"}


def test_the_pasted_jobs_skills_are_read_while_the_resumes_are(index, monkeypatch):
    # Each of the two first calls waits for the other to start: run one after the other, they never meet.
    both = threading.Barrier(2, timeout=5)
    first = {"ResumeProfile", "JobSkills"}
    met, budgets = [], []

    class Meeting:
        def complete_json(self, prompt, schema, fast):
            name = schema.__name__
            budgets.append(llm.time_left() is not None)
            if name in first:
                first.discard(name)
                try:
                    both.wait()
                    met.append(name)
                except threading.BrokenBarrierError:
                    pass
            return llm.MockProvider().complete_json(prompt, schema, fast)

    monkeypatch.setitem(llm.PROVIDERS, "meeting", Meeting)
    monkeypatch.setattr(config, "LLM_PROVIDER", "meeting")
    llm_answers()
    found = events(analyze(upload(jd=JD), stream=True))
    assert sorted(met) == ["JobSkills", "ResumeProfile"]
    assert budgets and all(budgets)  # the pasted job's thread runs within the same budget
    steps = [d["message"] for k, d in found if k == "step"]
    assert any(m.startswith("reading the pasted job description...") for m in steps)
    pasted = [d for k, d in found if k == "step" and d.get("stage") == "pasted"]
    assert len(pasted) == 1 and isinstance(pasted[0]["count"], int)
    assert found[-1][0] == "result" and found[-1][1]["matches"][0]["job_id"] in {"pasted", "fits", "data"}


def test_with_no_jobs_indexed_a_pasted_job_description_still_works(monkeypatch):
    monkeypatch.setattr(main, "job_index", lambda: retriever.JobIndex())
    r = analyze(upload())
    assert r.status_code == 503 and r.json()["code"] == "no_jobs"
    result = analyze(upload(jd=JD)).json()
    assert [m["job_id"] for m in result["matches"]] == ["pasted"]


def blank_pdf() -> bytes:
    """A valid PDF with no text in it, as a scanned resume is."""
    from pypdf import PdfWriter

    writer, out = PdfWriter(), io.BytesIO()
    writer.add_blank_page(width=200, height=200)
    writer.write(out)
    return out.getvalue()


@pytest.mark.parametrize("name, data, status, code", [
    ("photo.png", b"\x89PNG\r\n", 415, "unsupported_type"),
    ("resume.pdf", b"not a pdf at all", 422, "unreadable"),
    ("resume.pdf", "scanned", 422, "scanned_pdf"),
    ("resume.txt", b"", 422, "empty"),
    ("resume.txt", b"x" * (parser.MAX_BYTES + 1), 413, "too_large"),  # within the body limit: the parser says no
    ("resume.txt", b"x" * (uploads.MAX_BODY_BYTES + 1), 413, "too_large"),  # stopped while reading
])
def test_a_bad_file_gets_a_friendly_error(index, name, data, status, code):
    r = analyze(upload(blank_pdf() if data == "scanned" else data, name))
    assert r.status_code == status
    assert r.json() == {"error": r.json()["error"], "code": code} and r.json()["error"].endswith(".")


@pytest.mark.parametrize("kwargs, status, code", [
    ({"files": {"jd_text": (None, JD)}}, 400, "resume_required"),  # a job description alone
    ({"data": {"jd_text": JD}}, 415, "bad_request"),  # not multipart
    ({"json": {"resume": "text"}}, 415, "bad_request"),
    ({"content": b"--x\r\nbroken", "headers": {"Content-Type": "multipart/form-data"}}, 400, "bad_request"),
    ({"files": upload(jd="x" * (uploads.MAX_JD_CHARS + 1))}, 413, "too_large"),
])
def test_a_bad_request_gets_a_friendly_error(index, kwargs, status, code):
    r = client.post("/api/analyze", **kwargs)
    assert r.status_code == status and r.json()["code"] == code and "detail" not in r.json()


def test_rate_limit_per_client(index):
    main.app.state.limiter = RateLimiter(2)
    assert [analyze(upload(name="a.png")).status_code for _ in range(2)] == [415, 415]  # every request counts
    r = analyze(upload())
    assert r.status_code == 429 and r.json()["code"] == "rate_limited"
    assert 1 <= int(r.headers["Retry-After"]) <= 60 and r.headers["Retry-After"] in r.json()["error"]


def test_index_problems_are_friendly_errors(monkeypatch):
    def mismatched():
        raise retriever.IndexMismatch("built with 'other-model'")

    monkeypatch.setattr(main, "job_index", mismatched)
    r = analyze(upload())
    assert r.status_code == 503 and r.json()["code"] == "index_unavailable" and "other-model" not in r.text


def test_without_the_llm_scores_still_come_with_notices(index):
    """No mock responses: every LLM call fails, and the analysis falls back on keywords."""
    r = analyze(upload())
    assert r.status_code == 200
    result = r.json()
    assert codes(result) == ["skills_by_keyword", "rewrites_unavailable"]
    assert result["matches"][0]["job_id"] == "fits" and result["matches"][0]["score"] == 86
    assert all(b["status"] == "kept" for m in result["matches"] for b in m["bullets"])


def test_progress_is_streamed_then_the_result(index):
    llm_answers()
    found = events(analyze(upload(), stream=True))
    steps = [data["message"] for kind, data in found if kind == "step"]
    assert steps == ["parsing resume... OK", "extracting skills... 3 found", "scanning 2 jobs...",
                     "analyzing top 2...", "rewriting bullets..."]
    # Each step also gives its stage and count, for the live radar: counts only, never resume text.
    stages = [(data.get("stage"), data.get("count")) for kind, data in found if kind == "step"]
    assert stages == [("parse", None), ("skills", 3), ("jobs", 2), ("analyze", 2), ("rewrite", None)]
    for kind, data in found:
        if kind == "step":
            assert set(data) <= {"message", "stage", "count"}
    kind, result = found[-1]
    assert kind == "result" and result["matches"][0]["bullets"][0]["suggested"] == REWORDED
    assert [k for k, _ in found].count("result") == 1


class Busy(Exception):
    code = 503  # read like google-genai's APIError.code


@pytest.fixture
def busy_gemini(monkeypatch):
    """A provider whose main model is always overloaded, retried by llm.py's own loop, with a
    fallback model that answers from the mock responses."""

    class BusyGemini:
        def complete_json(self, prompt, schema, fast):
            def call(model):
                if model == "main-model":
                    raise Busy()
                return llm.MockProvider().complete_json(prompt, schema, fast)

            return llm._with_retries("Gemini", call, "main-model", "lite-model", prompt)

    monkeypatch.setitem(llm.PROVIDERS, "busygemini", BusyGemini)
    monkeypatch.setattr(config, "LLM_PROVIDER", "busygemini")


def test_retries_and_the_fallback_model_are_streamed(index, busy_gemini, sleeps):
    llm_answers()
    found = events(analyze(upload(), stream=True))
    notices = [data["message"] for kind, data in found if kind == "notice"]
    assert notices[:5] == [f"Gemini busy, retrying ({n}/4)..." for n in range(1, 5)] + [
        "Gemini still busy, using fallback model lite-model..."]
    calls = llm.mock_call_count(ResumeProfile) + llm.mock_call_count(Advice)  # answered by the fallback
    assert calls == 3 and len(sleeps) == 4 * calls  # the profile, and the advice asked twice
    kind, result = found[-1]
    assert kind == "result" and codes(result) == ["fallback_model"]
    assert result["matches"][0]["bullets"][0]["status"] == "reworded"


def test_a_budget_too_short_to_retry_finishes_without_the_ai(index, busy_gemini, sleeps, monkeypatch):
    monkeypatch.setattr(config, "ANALYZE_DEADLINE_SECONDS", pipeline.LLM_RESERVE + 1)  # 1 s for the LLM
    llm_answers()
    found = events(analyze(upload(), stream=True))
    assert sleeps == []  # the first wait (about 2 s) would not fit
    assert [d["message"] for k, d in found if k == "notice"] == [
        "Gemini still busy: out of time, finishing without the AI"]
    assert codes(found[-1][1]) == ["deadline", "skills_by_keyword", "rewrites_unavailable"]


@pytest.fixture
def stuck_llm(monkeypatch):
    """A provider whose requests hang, ignoring their timeouts, until the test ends."""
    release = threading.Event()

    class Stuck:
        def complete_json(self, prompt, schema, fast):
            release.wait(10)
            raise llm.LLMError("gave up")

    monkeypatch.setitem(llm.PROVIDERS, "stuck", Stuck)
    monkeypatch.setattr(config, "LLM_PROVIDER", "stuck")
    monkeypatch.setattr(config, "ANALYZE_DEADLINE_SECONDS", 0.5)
    monkeypatch.setattr(pipeline, "LLM_RESERVE", 0.2)
    yield release
    release.set()


@pytest.mark.parametrize("stream", [False, True])
def test_past_the_deadline_scores_come_back_with_keyword_skills(index, stuck_llm, stream):
    # One event loop for the whole test, as under uvicorn. A TestClient used without `with` runs
    # each request on a loop of its own, whose shutdown waits for the stuck request's thread.
    with TestClient(main.app) as app_client:
        started = time.monotonic()
        r = app_client.post("/api/analyze", files=upload(), headers={"Accept": "text/event-stream"} if stream else {})
        elapsed = time.monotonic() - started
        stuck_llm.set()
    assert elapsed < 5
    if stream:
        found = events(r)
        assert ("notice", {"message": "time limit reached: finishing without the AI..."}) in found
        result = found[-1][1]
    else:
        result = r.json()
    assert codes(result) == ["deadline", "skills_by_keyword", "rewrites_unavailable"]
    assert "could not reword your bullets right now" in " ".join(n["message"] for n in result["notices"]).lower()
    fits = result["matches"][0]
    assert fits["job_id"] == "fits" and fits["score"] == 86
    assert all(b["suggested"] == b["original"] for b in fits["bullets"])


def test_an_unexpected_failure_is_a_friendly_error_that_quotes_nothing(index, monkeypatch, caplog):
    def broken(text, **kwargs):
        raise ValueError(f"could not handle {text}")  # an exception message that quotes the resume

    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(pipeline.analyzer, "analyze", broken)
    r = analyze(upload())
    assert r.status_code == 500 and r.json()["code"] == "internal"
    assert ("error", pipeline.FAILED) == events(analyze(upload(), stream=True))[-1]
    assert SECRET not in r.text and SECRET not in caplog.text and "ValueError" in caplog.text


def test_no_resume_text_in_logs_progress_or_errors(index, busy_gemini, sleeps, caplog):
    """Everything a request can send back or log, on the paths that run, minus the result's own
    copy of the resume (resume_text, bullets and diff phrases, which the diff view shows)."""
    caplog.set_level(logging.DEBUG)
    secret_name = f"{SECRET}_resume.txt"
    llm_answers()
    outputs = []
    found = events(analyze(upload(name=secret_name), stream=True))
    outputs += [json.dumps(data) for kind, data in found if kind != "result"]
    result = found[-1][1]
    outputs.append(json.dumps({**result, "resume_text": ""}))
    outputs.append(json.dumps({**analyze(upload(name=secret_name)).json(), "resume_text": ""}))
    for files in (upload(blank_pdf(), f"{SECRET}.pdf"), upload(RESUME, f"{SECRET}.png"),
                  upload(RESUME.encode() * (uploads.MAX_BODY_BYTES // len(RESUME) + 1), secret_name),
                  {"jd_text": (None, RESUME)}):
        outputs.append(analyze(files).text)
    lines = [line for line in RESUME.splitlines() if len(line) > 12]
    logged = caplog.text
    assert SECRET not in logged and not [line for line in lines if line in logged]
    for output in outputs:
        assert SECRET not in output, output[:200]
    assert any("Gemini busy" in o for o in outputs)  # the retries did run


def test_uploads_never_touch_the_disk(index, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("an upload was written to a temporary file")

    for name in ("TemporaryFile", "NamedTemporaryFile", "mkstemp"):
        monkeypatch.setattr(tempfile, name, refuse)
    big = b"word " * (3 * 1024 * 1024 // 5)  # 3 MB: past the 1 MB at which Starlette would spool to disk
    assert analyze(upload(big, "big.png")).json()["code"] == "unsupported_type"
    llm_answers()
    assert analyze(upload()).status_code == 200


def test_cors_comes_from_the_settings(monkeypatch):
    preflight = {"Origin": "https://app.example", "Access-Control-Request-Method": "POST"}
    assert "access-control-allow-origin" not in client.options("/api/analyze", headers=preflight).headers
    monkeypatch.setattr(config, "CORS_ORIGINS", ["https://app.example"])
    allowed = TestClient(main.create_app())
    r = allowed.options("/api/analyze", headers=preflight)
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == "https://app.example"
    other = allowed.options("/api/analyze", headers={**preflight, "Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in other.headers


# ---------------------------------------------------------------- startup

def test_startup_loads_the_model_and_the_index_and_says_how_long_it_took(index, monkeypatch, caplog):
    embedded = []
    monkeypatch.setattr(retriever, "embed_texts", lambda texts: embedded.append(texts) or fake_embed(texts))
    monkeypatch.setattr(index, "_embed", retriever.embed_texts)
    caplog.set_level(logging.INFO)
    with TestClient(main.create_app()):
        assert embedded  # before any request
    assert re.search(r"startup took \d+\.\ds: loaded the embedding model and a job index of 2 jobs", caplog.text)


def test_startup_loads_the_model_even_with_no_jobs_indexed(monkeypatch, caplog):
    embedded = []
    empty = retriever.JobIndex(embed=lambda texts: embedded.append(texts) or fake_embed(texts))
    monkeypatch.setattr(main, "job_index", lambda: empty)
    caplog.set_level(logging.INFO)
    with TestClient(main.create_app()):
        assert embedded
    assert "loaded the embedding model and a job index of 0 jobs" in caplog.text


def test_a_failed_warm_up_does_not_stop_the_server(monkeypatch, caplog):
    def broken():
        raise RuntimeError("no disk")

    monkeypatch.setattr(main, "job_index", broken)
    with TestClient(main.create_app()) as started:
        assert started.get("/api/health").json() == {"status": "ok"}
    assert "warming up failed (RuntimeError)" in caplog.text


# ---------------------------------------------------------------- jobs

def test_jobs_lists_the_indexed_jobs_for_browsing(index):
    r = client.get("/api/jobs")
    assert r.status_code == 200
    data = r.json()
    assert data["count"] == 2
    assert [j["job_id"] for j in data["jobs"]] == ["data", "fits"]
    fits = data["jobs"][1]
    assert set(fits) == {"job_id", "title", "company", "location", "required_skills"}  # no description
    assert fits["title"] == "Research engineer" and fits["company"] == "B"
    assert {"skill": "Docker", "importance": "low"} in fits["required_skills"]
    assert "Python, PyTorch and Docker." not in r.text


def test_jobs_hold_no_resume_data_after_an_analysis(index):
    llm_answers()
    assert analyze(upload(jd=JD)).status_code == 200
    r = client.get("/api/jobs")
    assert r.json()["count"] == 2  # a pasted job is not added to the index
    for line in RESUME.splitlines() + [SECRET, CLASSIFIER, REWORDED, JD]:
        if len(line.strip()) > 8:
            assert line.strip() not in r.text


def test_jobs_report_an_index_that_cannot_be_opened(monkeypatch):
    def broken():
        raise RuntimeError("no disk")

    monkeypatch.setattr(main, "job_index", broken)
    r = client.get("/api/jobs")
    assert r.status_code == 503 and r.json()["code"] == "index_unavailable"
    assert "no disk" not in r.text


def test_frontend_files_are_revalidated_on_each_load():
    for path in ("/", "/js/router.js", "/css/pages.css", "/assets/logo-full.svg"):
        assert client.get(path).headers["cache-control"] == "no-cache", path
    assert "no-cache" not in client.get("/api/health").headers.get("cache-control", "")


def test_a_rate_limited_groq_is_retried_once_then_the_scan_uses_keywords(index, sleeps, monkeypatch):
    replies = []

    def limited(payload, timeout):
        replies.append(payload["model"])
        return 429, {"retry-after": "2", "x-ratelimit-limit-tokens": "8000"}, {"error": {"message": "Rate limit"}}

    monkeypatch.setattr(config, "LLM_PROVIDER", "groq")
    monkeypatch.setattr(config, "GROQ_API_KEY", "gsk_" + "x" * 40)
    monkeypatch.setattr(llm, "_groq_post", limited)
    found = events(analyze(upload(), stream=True))
    assert len(replies) == 4 and len(sleeps) == 2  # the profile and the advice: each tried twice
    assert [d["message"] for k, d in found if k == "notice"] == ["Groq rate-limited, retrying (1/1)..."] * 2
    kind, result = found[-1]
    assert kind == "result" and codes(result) == ["skills_by_keyword", "rewrites_unavailable"]
    messages = [n["message"] for n in result["notices"]]
    assert all(m.startswith("Groq hit its rate limit") for m in messages)
    assert result["matches"][0]["job_id"] == "fits" and result["matches"][0]["score"] == 86


def test_the_provider_in_use_is_named_for_privacy_notices(monkeypatch):
    assert client.get("/api/provider").json() == {"provider": "mock", "name": None, "model": None,
                                                  "sends_resume": False}
    monkeypatch.setattr(config, "LLM_PROVIDER", "groq")
    monkeypatch.setattr(config, "GROQ_API_KEY", "gsk_" + "y" * 40)
    r = client.get("/api/provider")
    assert r.json() == {"provider": "groq", "name": "Groq", "model": "groq-model", "sends_resume": True}
    assert "gsk_" not in r.text
