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

from backend import config, llm, main, parser, pipeline, retriever, rewriter, uploads  # noqa: E402
from backend.ratelimit import DailyCap, RateLimiter  # noqa: E402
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
    rewrites, main.app.state.rewrite_limiter = main.app.state.rewrite_limiter, RateLimiter(1000)
    cap, main.app.state.rewrite_cap = main.app.state.rewrite_cap, DailyCap(1000)
    monkeypatch.setattr(config, "ANALYZE_DEADLINE_SECONDS", 90.0)
    monkeypatch.setattr(config, "TRUSTED_PROXY_HOPS", 0)
    monkeypatch.setattr(config, "CLIENT_IP_HEADER", "")
    yield
    main.app.state.limiter, main.app.state.rewrite_limiter, main.app.state.rewrite_cap = limiter, rewrites, cap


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


@pytest.fixture(autouse=True)
def no_llm_in_a_scan(monkeypatch, request):
    """A scan must never ask the LLM; only POST /api/rewrite may (its tests opt out with `rewrites`)."""
    if "rewrites" in request.fixturenames:
        return

    def refuse(*args, **kwargs):
        raise AssertionError("a scan asked the LLM")

    monkeypatch.setattr(llm, "generate_json", refuse)


@pytest.fixture
def rewrites():
    """POST /api/rewrite may ask the (mock) LLM."""
    llm.set_mock_response(Advice, {"rewrites": [{"job_id": "fits", "bullet_id": 1, "suggested": REWORDED}],
                                   "tips": []})


def upload(text: str | bytes = RESUME, name: str = "resume.txt", jd: str | None = None) -> dict:
    files = {"resume": (name, text.encode() if isinstance(text, str) else text, "application/octet-stream")}
    if jd is not None:
        files["jd_text"] = (None, jd)
    return files


def analyze(files=None, stream: bool = False, **kwargs):
    headers = ({"Accept": "text/event-stream"} if stream else {}) | kwargs.pop("headers", {})
    return client.post("/api/analyze", files=files, headers=headers, **kwargs)


def events(response) -> list[tuple[str, dict]]:
    assert response.headers["content-type"].startswith("text/event-stream")
    found = []
    for block in response.text.strip().split("\n\n"):
        if block.startswith(":"):
            continue  # a keep-alive comment
        kind = re.search(r"^event: (.+)$", block, re.M).group(1)
        found.append((kind, json.loads(re.search(r"^data: (.+)$", block, re.M).group(1))))
    return found


def codes(result: dict) -> list[str]:
    return [n["code"] for n in result["notices"]]


def test_analyze_returns_json_shaped_like_the_mock_data(index):
    r = analyze(upload())
    assert r.status_code == 200
    result, mock_data = r.json(), client.get("/api/mock").json()
    assert set(result) == set(mock_data)
    assert set(result["matches"][0]) == set(mock_data["matches"][0])
    assert [m["job_id"] for m in result["matches"]] == ["fits", "data"]
    fits = result["matches"][0]
    assert fits["score"] == 86 and fits["missing_skills"][0]["suggestion"] == rewriter.default_tip("Docker")
    # As written, with its project's skills, ready for POST /api/rewrite.
    assert fits["bullets"][0] == {"original": CLASSIFIER, "suggested": CLASSIFIER, "status": "original",
                                  "reason": rewriter.NOT_TAILORED_REASON, "project_skills": ["PyTorch"]}
    assert result["notices"] == []


def test_a_pasted_job_description_is_analysed_alongside_the_indexed_jobs(index):
    result = analyze(upload(jd=JD)).json()
    pasted = next(m for m in result["matches"] if m["job_id"] == pipeline.PASTED_JOB_ID)
    assert pasted["title"] == "Backend Developer" and "Python" in pasted["matched_skills"]
    assert {"FastAPI", "Docker"} <= {g["skill"] for g in pasted["missing_skills"]}
    assert {m["job_id"] for m in result["matches"]} == {"pasted", "fits", "data"}


def test_the_pasted_job_is_read_by_keyword_and_reported_as_a_step(index):
    found = events(analyze(upload(jd=JD), stream=True))
    pasted = [d for k, d in found if k == "step" and d.get("stage") == "pasted"]
    assert len(pasted) == 1 and pasted[0]["count"] == 3  # Python, FastAPI and Docker
    assert pasted[0]["message"] == "reading the pasted job description... 3 skills found"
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


def test_progress_is_streamed_then_the_result(index):
    found = events(analyze(upload(), stream=True))
    steps = [data["message"] for kind, data in found if kind == "step"]
    assert steps == ["parsing resume... OK", "extracting skills... 3 found", "scanning 2 jobs...",
                     "analyzing top 2..."]
    # Each step also gives its stage and count, for the live radar: counts only, never resume text.
    stages = [(data.get("stage"), data.get("count")) for kind, data in found if kind == "step"]
    assert stages == [("parse", None), ("skills", 3), ("jobs", 2), ("analyze", 2)]
    for kind, data in found:
        if kind == "step":
            assert set(data) <= {"message", "stage", "count"}
    kind, result = found[-1]
    assert kind == "result" and result["matches"][0]["bullets"][0]["status"] == "original"
    assert [k for k, _ in found].count("result") == 1


@pytest.fixture
def stuck_scan(monkeypatch):
    """An analysis that hangs until the test ends."""
    release = threading.Event()
    real = pipeline._analyze

    def stuck(*args):
        release.wait(10)
        return real(*args)

    monkeypatch.setattr(pipeline, "_analyze", stuck)
    monkeypatch.setattr(config, "ANALYZE_DEADLINE_SECONDS", 0.3)
    yield release
    release.set()


@pytest.mark.parametrize("stream", [False, True])
def test_past_the_deadline_the_scan_is_a_friendly_error(index, stuck_scan, stream):
    with TestClient(main.app) as app_client:
        started = time.monotonic()
        r = app_client.post("/api/analyze", files=upload(), headers={"Accept": "text/event-stream"} if stream else {})
        elapsed = time.monotonic() - started
        stuck_scan.set()
    assert elapsed < 5
    if stream:
        assert events(r)[-1] == ("error", pipeline.TIMED_OUT)
    else:
        assert r.status_code == 504 and r.json()["code"] == "timeout"


def test_a_slow_scan_streams_keep_alive_comments_until_its_result(index, monkeypatch):
    release = threading.Event()
    real = pipeline._analyze

    def slow(*args):
        release.wait(0.5)  # a scan that is slow but within its deadline
        return real(*args)

    monkeypatch.setattr(pipeline, "_analyze", slow)
    monkeypatch.setattr(main, "KEEPALIVE_SECONDS", 0.05)
    with TestClient(main.app) as app_client:
        r = app_client.post("/api/analyze", files=upload(), headers={"Accept": "text/event-stream"})
    assert r.text.count(main.KEEPALIVE) >= 3
    found = events(r)
    assert found[0][0] == "step" and found[-1][0] == "result"


def test_an_unexpected_failure_is_a_friendly_error_that_quotes_nothing(index, monkeypatch, caplog):
    def broken(text, **kwargs):
        raise ValueError(f"could not handle {text}")  # an exception message that quotes the resume

    caplog.set_level(logging.DEBUG)
    monkeypatch.setattr(pipeline.analyzer, "analyze", broken)
    r = analyze(upload())
    assert r.status_code == 500 and r.json()["code"] == "internal"
    assert ("error", pipeline.FAILED) == events(analyze(upload(), stream=True))[-1]
    assert SECRET not in r.text and SECRET not in caplog.text and "ValueError" in caplog.text


def test_no_resume_text_in_logs_progress_or_errors(index, caplog, monkeypatch):
    """Everything a request can send back or log, on the paths that run, minus the result's own
    copy of the resume (resume_text, bullets and diff phrases, which the diff view shows)."""
    caplog.set_level(logging.DEBUG)
    secret_name = f"{SECRET}_resume.txt"
    outputs = []
    found = events(analyze(upload(name=secret_name), stream=True))
    outputs += [json.dumps(data) for kind, data in found if kind != "result"]
    result = found[-1][1]
    outputs.append(json.dumps({**result, "resume_text": "", "matches": []}))
    for files in (upload(blank_pdf(), f"{SECRET}.pdf"), upload(RESUME, f"{SECRET}.png"),
                  upload(RESUME.encode() * (uploads.MAX_BODY_BYTES // len(RESUME) + 1), secret_name),
                  {"jd_text": (None, RESUME)}):
        outputs.append(analyze(files).text)
    # A rewrite's errors and logs, when the LLM fails and when the request is invalid.
    secret_bullet = f"Built a {SECRET} classifier using PyTorch"
    for body in ({**REWRITE, "bullets": [{"text": secret_bullet, "project_skills": []}]},
                 {**REWRITE, "bullets": [{"text": secret_bullet, "extra": SECRET}]},
                 {**REWRITE, "bullets": [{"text": secret_bullet * 20}]}):
        outputs.append(client.post("/api/rewrite", json=body).text)
    lines = [line for line in RESUME.splitlines() if len(line) > 12]
    logged = caplog.text
    assert SECRET not in logged and not [line for line in lines if line in logged]
    for output in outputs:
        assert SECRET not in output, output[:200]


def test_uploads_never_touch_the_disk(index, monkeypatch):
    def refuse(*args, **kwargs):
        raise AssertionError("an upload was written to a temporary file")

    for name in ("TemporaryFile", "NamedTemporaryFile", "mkstemp"):
        monkeypatch.setattr(tempfile, name, refuse)
    big = b"word " * (3 * 1024 * 1024 // 5)  # 3 MB: past the 1 MB at which Starlette would spool to disk
    assert analyze(upload(big, "big.png")).json()["code"] == "unsupported_type"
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


def test_the_provider_in_use_is_named_for_privacy_notices(monkeypatch):
    assert client.get("/api/provider").json() == {"provider": "mock", "name": None, "model": None,
                                                  "sends_resume": False}
    monkeypatch.setattr(config, "LLM_PROVIDER", "groq")
    monkeypatch.setattr(config, "GROQ_API_KEY", "gsk_" + "y" * 40)
    r = client.get("/api/provider")
    assert r.json() == {"provider": "groq", "name": "Groq", "model": "groq-model", "sends_resume": True}
    assert "gsk_" not in r.text


# ---------------------------------------------------------------- POST /api/rewrite

REWRITE = {"job_id": "fits", "title": "Research engineer", "skills": ["Python", "PyTorch"],
           "bullets": [{"text": CLASSIFIER, "project_skills": ["PyTorch"]}]}


def test_a_rewrite_tailors_only_the_bullets_it_is_sent(rewrites, monkeypatch):
    prompts, real = [], llm.generate_json

    def spy(prompt, schema, fast=False):
        prompts.append(prompt)
        return real(prompt, schema, fast)

    monkeypatch.setattr(llm, "generate_json", spy)
    r = client.post("/api/rewrite", json=REWRITE)
    assert r.status_code == 200
    assert r.json() == {"job_id": "fits", "bullets": [{
        "original": CLASSIFIER, "suggested": REWORDED, "status": "reworded",
        "reason": "Reworded for a job that asks for PyTorch.", "project_skills": ["PyTorch"]}]}
    assert len(prompts) == 1 and CLASSIFIER in prompts[0] and "MISSING SKILLS\nnone" in prompts[0]


def test_a_rewrite_that_fails_the_checks_is_kept_as_written(rewrites):
    llm.set_mock_response(Advice, {"rewrites": [{"job_id": "fits", "bullet_id": 1,
                                                 "suggested": "Led a team of 10 to build a PyTorch classifier"}],
                                   "tips": []})
    bullet = client.post("/api/rewrite", json=REWRITE).json()["bullets"][0]
    assert bullet["status"] == "kept" and bullet["suggested"] == CLASSIFIER
    assert llm.mock_call_count(Advice) == 2  # asked once more, then kept


@pytest.mark.parametrize("rate_limited, code, says", [
    (True, "llm_busy", "is at its rate limit"), (False, "llm_unavailable", "could not reword your bullets")])
def test_a_busy_or_unavailable_llm_is_a_503_for_that_panel_only(rewrites, monkeypatch, rate_limited, code, says):
    def fail(prompt, schema, fast=False):
        raise llm.LLMError("Groq request failed (GroqHTTPError, HTTP 429)", rate_limited=rate_limited)

    monkeypatch.setattr(llm, "generate_json", fail)
    monkeypatch.setattr(config, "LLM_PROVIDER", "groq")
    r = client.post("/api/rewrite", json=REWRITE)
    assert r.status_code == 503 and r.json()["code"] == code
    assert r.json()["error"].startswith("Groq ") and says in r.json()["error"]


def test_a_rewrite_runs_within_its_deadline(rewrites, monkeypatch):
    budgets = []

    def answer(prompt, schema, fast=False):
        budgets.append(llm.time_left())
        return Advice(rewrites=[], tips=[])

    monkeypatch.setattr(llm, "generate_json", answer)
    monkeypatch.setattr(config, "REWRITE_DEADLINE_SECONDS", 40)
    client.post("/api/rewrite", json=REWRITE)
    assert budgets and all(b is not None and 0 < b <= 40 for b in budgets)  # so Groq retries once, not four times


@pytest.mark.parametrize("body, status", [
    ({**REWRITE, "bullets": []}, 422),
    ({**REWRITE, "bullets": REWRITE["bullets"] * 4}, 422),
    ({**REWRITE, "bullets": [{"text": "x" * 401}]}, 422),
    ({**REWRITE, "resume_text": "the whole resume"}, 422),  # only the bullets may be sent
    ({k: v for k, v in REWRITE.items() if k != "title"}, 422),
])
def test_a_bad_rewrite_request_is_refused_before_any_llm_call(body, status):
    r = client.post("/api/rewrite", json=body)
    assert r.status_code == status and r.json()["code"] == "bad_request"
    assert "x" * 50 not in r.text and "whole resume" not in r.text


def test_a_rewrite_request_must_be_small_json():
    assert client.post("/api/rewrite", content=b"{}", headers={"Content-Type": "text/plain"}).status_code == 415
    big = {**REWRITE, "title": "t" * 9000}
    assert client.post("/api/rewrite", json=big).status_code == 413


def test_rewrites_have_their_own_rate_limit(rewrites):
    limiter, main.app.state.rewrite_limiter = main.app.state.rewrite_limiter, RateLimiter(1)
    try:
        assert client.post("/api/rewrite", json=REWRITE).status_code == 200
        r = client.post("/api/rewrite", json=REWRITE)
        assert r.status_code == 429 and r.json()["code"] == "rate_limited" and "Retry-After" in r.headers
    finally:
        main.app.state.rewrite_limiter = limiter


def test_a_rewrite_logs_its_tokens_but_no_bullet(rewrites, caplog):
    caplog.set_level(logging.INFO)
    client.post("/api/rewrite", json=REWRITE)
    done = [r.getMessage() for r in caplog.records if r.getMessage().startswith("rewrite done")]
    assert done and "LLM requests" in done[0] and "prompt and" in done[0]
    assert CLASSIFIER not in caplog.text and REWORDED not in caplog.text


def test_behind_a_proxy_each_client_has_its_own_limit_and_cannot_forge_another(index, monkeypatch):
    monkeypatch.setattr(config, "TRUSTED_PROXY_HOPS", 1)
    main.app.state.limiter = RateLimiter(1)
    via = lambda chain: analyze(upload(), headers={"X-Forwarded-For": chain}).status_code  # noqa: E731
    assert via("203.0.113.7") == 200
    assert via("198.51.100.4") == 200  # another client behind the same proxy
    assert via("9.9.9.9, 203.0.113.7") == 429  # a made-up entry on the left changes nothing


def test_the_daily_cap_stops_rewrites_with_a_clear_message(rewrites, monkeypatch):
    main.app.state.rewrite_cap = DailyCap(1)
    assert client.post("/api/rewrite", json=REWRITE).status_code == 200
    asked = []
    monkeypatch.setattr(llm, "generate_json", lambda *a, **k: asked.append(1))
    r = client.post("/api/rewrite", json=REWRITE)
    assert r.status_code == 429 and r.json()["code"] == "daily_cap" and not asked
    assert "Scanning still works" in r.json()["error"] and "1 a day" in r.json()["error"]
    assert 0 < int(r.headers["Retry-After"]) <= 86_400


@pytest.mark.parametrize("sent, then", [(False, 200), (True, 429)])
def test_a_failed_rewrite_counts_toward_the_cap_only_if_a_request_was_sent(rewrites, monkeypatch, sent, then):
    main.app.state.rewrite_cap = DailyCap(1)
    real = llm.generate_json

    def fail(prompt, schema, fast=False):
        if sent:
            llm._sent()  # as the Groq provider does before each request
        raise llm.LLMError("Groq request failed (HTTP 429)", rate_limited=True)

    monkeypatch.setattr(llm, "generate_json", fail)
    assert client.post("/api/rewrite", json=REWRITE).status_code == 503
    monkeypatch.setattr(llm, "generate_json", real)
    assert client.post("/api/rewrite", json=REWRITE).status_code == then
