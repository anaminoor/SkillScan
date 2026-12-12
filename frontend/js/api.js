/* Data access: the live analysis (POST /api/analyze, streamed as server-sent events) and the
   sample data (GET /api/mock). Nothing is stored: results live only in the open page. */
(function () {
  const PASTED_JOB_ID = "pasted";
  // The same limits as the server (backend/parser.py MAX_BYTES, backend/uploads.py MAX_JD_CHARS).
  const MAX_BYTES = 5 * 1024 * 1024;
  const MAX_JD_CHARS = 50000;
  const FILE_TYPES = [".pdf", ".docx", ".txt"];
  // The server is never silent for longer than one AI request (at most 120 s; retries are announced),
  // so a longer silence means the connection is gone. A total limit would cut off a slow but healthy run.
  const SILENCE_LIMIT_MS = 150000;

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

  /** A problem the server would report, caught before uploading; same codes and words. */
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

  /** Run the live analysis. on.step(message) and on.notice(message) hear its progress.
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
          if (kind === "step") on.step(data.message);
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

  /** GET a small JSON resource (no resume data in it), as a promise shared by every page that asks. */
  const shared = {};
  function getJSON(path) {
    if (!shared[path]) {
      shared[path] = fetch(path).then((res) => {
        if (!res.ok) throw new ApiError(`The server answered ${res.status}.`, "http_" + res.status, res.status);
        return res.json();
      }).catch((e) => {
        delete shared[path]; // the next visit asks again
        throw e instanceof ApiError ? e : new ApiError("Could not reach the server.", "network");
      });
    }
    return shared[path];
  }
  const getStatus = () => getJSON("/api/status");
  const getJobs = () => getJSON("/api/jobs");

  window.SS = Object.assign(window.SS || {}, {
    analyze, loadMock, getStatus, getJobs, checkFile, ApiError, PASTED_JOB_ID, MAX_JD_CHARS,
  });
})();
