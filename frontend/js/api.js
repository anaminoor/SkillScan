/* Data access: the live analysis (POST /api/analyze, streamed as server-sent events), one job's
   bullet rewrite (POST /api/rewrite), the sample data (GET /api/mock), the job list (GET /api/jobs)
   and the LLM provider in use (GET /api/provider). Nothing is stored: results live only in the open page. */
(function () {
  const PASTED_JOB_ID = "pasted";
  // The same limits as the server (backend/parser.py MAX_BYTES, backend/uploads.py MAX_JD_CHARS).
  const MAX_BYTES = 5 * 1024 * 1024;
  const MAX_JD_CHARS = 50000;
  const FILE_TYPES = [".pdf", ".docx", ".txt"];
  // A scan makes no LLM request, and while it works the server sends a keep-alive comment every
  // 15 s (main.KEEPALIVE_SECONDS), however slow its CPU, so a longer silence means the
  // connection is gone.
  const SILENCE_LIMIT_MS = 60000;

  class ApiError extends Error {
    /** code: the API's error code, or one of network / timeout / incomplete / http_<status>. */
    constructor(message, code, status, retryAfter) {
      super(message);
      this.code = code;
      this.status = status || 0;
      this.retryAfter = retryAfter || 0;
    }
  }

  /** Your pasted job first, then best match first. */
  function order(data) {
    data.matches.sort((a, b) => (b.job_id === PASTED_JOB_ID) - (a.job_id === PASTED_JOB_ID) || b.score - a.score);
    return data;
  }

  async function loadMock() {
    let res;
    try {
      res = await fetch("/api/mock");
    } catch (e) {
      throw new ApiError("Could not reach the server. Check your connection and try again.", "network");
    }
    if (!res.ok) throw new ApiError("Could not load the sample data. Try again.", "http_" + res.status, res.status);
    return order(await res.json());
  }

  /** Every indexed job, for browsing (GET /api/jobs: no descriptions, nothing from a resume). */
  async function loadJobs() {
    let res;
    try {
      res = await fetch("/api/jobs");
    } catch (e) {
      throw new ApiError("Could not reach the server. Check your connection and try again.", "network");
    }
    if (!res.ok) throw await errorFrom(res);
    return res.json();
  }

  /** A problem the server would report, caught before uploading; same codes and words. */
  let providerAsked = null;

  /** Which LLM provider gets resume text: {provider, name, model, sends_resume}. Asked once per load. */
  function loadProvider() {
    providerAsked = providerAsked || fetch("/api/provider")
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      })
      .catch((e) => {
        providerAsked = null; // ask again next time
        throw e;
      });
    return providerAsked;
  }

  /** The skills a bullet may lead with for this job: those it asks for that the resume covers. */
  function coveredSkills(m) {
    return [...new Set([...m.matched_skills, ...m.partial_skills.map((p) => p.via)])].slice(0, 40);
  }

  /** Tailor one job's untailored bullets (1-3, as the scan chose them): only those bullets, the
      job's title and the skills it asks for are sent, never the rest of the resume. */
  async function rewrite(m) {
    const bullets = m.bullets.filter((b) => b.status === "original")
      .map((b) => ({ text: b.original, project_skills: b.project_skills || [] }));
    let res;
    try {
      res = await fetch("/api/rewrite", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ job_id: m.job_id, title: m.title, skills: coveredSkills(m), bullets }),
      });
    } catch (e) {
      throw new ApiError("Could not reach the server. Check your connection and try again.", "network");
    }
    if (!res.ok) throw await errorFrom(res);
    return res.json();
  }

  function checkFile(file) {
    const name = file.name.toLowerCase();
    if (!FILE_TYPES.some((t) => name.endsWith(t))) {
      return new ApiError("Unsupported file type. Upload a PDF, DOCX or .txt file.", "unsupported_type");
    }
    if (file.size > MAX_BYTES) return new ApiError("File is too large (limit 5 MB).", "too_large");
    if (!file.size) return new ApiError("The file is empty.", "empty");
    return null;
  }

  async function errorFrom(res) {
    let body = null;
    try { body = await res.json(); } catch (e) { /* not JSON: a proxy's error page, say */ }
    const retryAfter = Number(res.headers.get("Retry-After")) || 0;
    if (body && typeof body.error === "string") {
      return new ApiError(body.error, body.code || "http_" + res.status, res.status, retryAfter);
    }
    return new ApiError(`The server answered with an error (HTTP ${res.status}). Try again in a moment.`,
      "http_" + res.status, res.status, retryAfter);
  }

  /** Calls onEvent(kind, data) for each server-sent event in a fetch body, and heard() for each chunk. */
  async function readEvents(body, onEvent, heard) {
    const reader = body.getReader();
    const decoder = new TextDecoder();
    let buffer = "";
    for (;;) {
      const { value, done } = await reader.read();
      heard();
      buffer = (buffer + decoder.decode(value || new Uint8Array(), { stream: !done })).replace(/\r\n/g, "\n");
      let cut;
      while ((cut = buffer.indexOf("\n\n")) >= 0) {
        const block = buffer.slice(0, cut);
        buffer = buffer.slice(cut + 2);
        let kind = "message";
        const data = [];
        for (const line of block.split("\n")) {
          if (line.startsWith("event:")) kind = line.slice(6).trim();
          else if (line.startsWith("data:")) data.push(line.slice(5).replace(/^ /, ""));
        }
        if (data.length) onEvent(kind, JSON.parse(data.join("\n")));
      }
      if (done) return;
    }
  }

  function lostConnection(abort) {
    return abort.signal.aborted
      ? new ApiError("The server stopped answering. Try again in a few minutes.", "timeout")
      : new ApiError("Could not reach the server. Check your connection and try again.", "network");
  }

  /** Run the live analysis. on.step(message, data) and on.notice(message) hear its progress; a
      step's data may give its stage and count ({stage: "skills", count: 8}).
      Resolves with the result; rejects with an ApiError. */
  async function analyze(file, jdText, on) {
    const form = new FormData();
    form.append("resume", file);
    if (jdText) form.append("jd_text", jdText);
    const abort = new AbortController();
    let timer = 0;
    const heard = () => { clearTimeout(timer); timer = setTimeout(() => abort.abort(), SILENCE_LIMIT_MS); };
    heard();
    try {
      let res;
      try {
        res = await fetch("/api/analyze", {
          method: "POST", body: form, headers: { Accept: "text/event-stream" }, signal: abort.signal,
        });
      } catch (e) {
        throw lostConnection(abort);
      }
      if (!res.ok) throw await errorFrom(res);
      if (!(res.headers.get("Content-Type") || "").includes("text/event-stream")) return order(await res.json());

      let result = null;
      let failure = null;
      try {
        await readEvents(res.body, (kind, data) => {
          if (kind === "step") on.step(data.message, data);
          else if (kind === "notice") on.notice(data.message);
          else if (kind === "result") result = data;
          else if (kind === "error") failure = new ApiError(data.error, data.code, 500);
        }, heard);
      } catch (e) {
        throw lostConnection(abort);
      }
      if (failure) throw failure;
      if (!result) throw new ApiError("The connection closed before the analysis finished. Try again.", "incomplete");
      return order(result);
    } finally {
      clearTimeout(timer);
    }
  }

  window.SS = Object.assign(window.SS || {}, {
    analyze, rewrite, loadMock, loadJobs, loadProvider, checkFile, ApiError, PASTED_JOB_ID, MAX_JD_CHARS,
  });
})();
