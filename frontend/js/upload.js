/* Upload screen: the resume (required) and, optionally, one job to target. While the analysis runs,
   the log shows the server's real steps and notices; errors land in the same log, with what to do. */
(function () {
  const { el, clear, reducedMotion, analyze, loadMock, checkFile, ApiError, MAX_JD_CHARS } = window.SS;

  // A next step for each error code (the API's, and the page's own), shown under the server's message.
  const HINTS = {
    unsupported_type: "Choose a PDF, DOCX or .txt file.",
    too_large: "Choose a smaller file, or shorten the job description.",
    empty: "Choose another file.",
    no_text: "Choose another file.",
    scanned_pdf: "Export your resume from your editor as a PDF with real text, or as a DOCX file.",
    password_protected: "Save a copy without the password and upload that.",
    unreadable: "Export the file again, or try another format.",
    resume_required: "Choose your resume file.",
    bad_request: "Reload the page, then try again.",
    rate_limited: "Wait a moment before the next scan.",
    no_jobs: "Use the sample data, or try again later.",
    index_unavailable: "Use the sample data, or try again later.",
    internal: "Try again. If it keeps happening, use the sample data.",
    network: "Check your connection, then try again.",
    timeout: "Try again in a minute.",
    incomplete: "Try again.",
    no_matches: "Target a specific job by pasting its description, or use the sample data.",
  };
  const FILE_CODES = new Set(["unsupported_type", "too_large", "empty", "no_text", "scanned_pdf",
    "password_protected", "unreadable", "resume_required"]);
  const SAMPLE_CODES = new Set(["no_jobs", "index_unavailable", "internal", "no_matches"]);
  const QUIET_AFTER_S = 15; // with no news for this long, say the wait is normal
  // A live scan takes 2-8 s on the free server; past this, say so and offer the sample instead.
  const SLOW_AFTER_MS = 5000;

  function size(bytes) {
    return bytes < 1024 * 1024 ? `${Math.max(1, Math.round(bytes / 1024))} KB` : `${(bytes / 1048576).toFixed(1)} MB`;
  }
  function pause() {
    return new Promise((r) => setTimeout(r, reducedMotion() ? 0 : 350));
  }

  /** The terminal log: step lines, notices, errors, and a last line that keeps time while waiting. */
  function makeLog(panel) {
    const lines = el("div", { class: "lines", role: "log", "aria-live": "polite" });
    const clock = el("span", { class: "clock" });
    const working = el("div", { class: "line working", "aria-hidden": "true" }, [el("span", { class: "spin" }), clock]);
    let lastStep = null;
    let started = 0;
    let lastNews = 0;
    let ticker = null;

    function tick() {
      const now = Date.now();
      const total = Math.floor((now - started) / 1000);
      clock.textContent = (now - lastNews) / 1000 >= QUIET_AFTER_S
        ? `still working · ${total}s`
        : `working · ${total}s`;
    }
    function add(cls, parts) {
      const line = el("div", { class: `line ${cls}` }, parts);
      lines.append(line);
      panel.scrollTop = panel.scrollHeight;
      return line;
    }
    function closeStep() {
      if (!lastStep) return;
      lastStep.classList.add("done");
      if (lastStep.dataset.open) lastStep.append(" ", el("span", { class: "ok", text: "ok" }));
      lastStep = null;
    }
    function stop() {
      clearInterval(ticker);
      ticker = null;
      working.remove();
    }
    /** An empty log, shown. */
    function open() {
      stop();
      lastStep = null;
      clear(lines);
      clear(panel).classList.remove("hidden");
      panel.append(lines);
    }
    return {
      open,
      start() {
        open();
        panel.append(working);
        started = lastNews = Date.now();
        tick();
        ticker = setInterval(tick, 1000);
      },
      step(message) {
        lastNews = Date.now();
        closeStep();
        if (message.endsWith("...")) {
          lastStep = add("step", [`$ ${message}`]);
          lastStep.dataset.open = "1"; // running until the next step: then it gets its "ok"
        } else {
          add("step done", [`$ ${message}`]); // arrives finished, with its count or "OK"
        }
        tick();
      },
      notice(message) {
        lastNews = Date.now();
        add("notice", [`! ${message}`]);
        tick();
      },
      done(message) {
        closeStep();
        stop();
        add("step done", [`$ ${message} `, el("span", { class: "ok", text: "ok" })]);
      },
      fail(error, actions) {
        if (!lines.isConnected) open();
        lastStep = null; // a step still running is where it failed: it gets no "ok"
        stop();
        add("err", [`✗ ${error.message}`]);
        const hint = HINTS[error.code];
        if (hint) add("hint", [`→ ${hint}`]);
        add("actions", actions);
      },
      stop,
    };
  }

  /** hooks (all optional): running(bool) when a scan or the sample load starts and stops;
      started({live}) as one begins; step(data) for each server step ({message, stage, count});
      finished(result, how) the moment a result arrives, as the log says done (onDone follows a
      moment later); failed(error) when a problem is shown (a scan's error, or a file refused
      before uploading). */
  function build(root, onDone, hooks) {
    let file = null;
    let running = false;
    const setRunning = (on) => { running = on; if (hooks && hooks.running) hooks.running(on); };

    const title = el("h1", { id: "up-title", text: "Scan your resume against the sample jobs" });
    const lede = el("p", { class: "lede" }, [
      "Rank your resume against SkillScan's sample job postings (fictional companies) and see your skill gaps. " +
        "It stays in memory and is never stored. ",
      window.SS.shell.providerNote("span"),
    ]);

    const prompt = el("div", { class: "prompt", text: "> drop your resume here or click to browse" });
    const hint = el("div", { class: "hint", text: "PDF, DOCX or .txt · up to 5 MB" });
    const input = el("input", { type: "file", accept: ".pdf,.docx,.txt", "aria-label": "Resume file" });
    const zone = el("label", { class: "dropzone", tabindex: "0" }, [prompt, hint, input]);

    const jd = el("textarea", {
      class: "jd", id: "jd-text", "aria-label": "Job description to target",
      placeholder: "Paste the job description: its title on the first line, then the requirements.",
    });
    const counter = el("span", { class: "counter", "aria-live": "polite" });
    const jdBox = el("div", { class: "jd-box hidden", id: "jd-box" }, [
      jd,
      el("div", { class: "jd-foot" }, [
        el("span", { class: "hint", text: "It shows as its own match, at the top of the results." }), counter,
      ]),
    ]);
    const jdToggle = el("button", {
      class: "jd-toggle", type: "button", "aria-expanded": "false", "aria-controls": "jd-box",
    }, ["+ Target a specific job ", el("span", { class: "opt", text: "optional" })]);

    const run = el("button", { class: "btn", type: "button", text: "Run scan" });
    const sample = el("button", { class: "btn ghost", type: "button", text: "Use sample data" });
    const sampleHint = el("span", { class: "sample-hint", text: "no upload needed" });
    const logPanel = el("div", { class: "log panel hidden" });
    const log = makeLog(logPanel);
    const slowNote = el("p", { class: "slow-note hidden", role: "status" });
    let scanId = 0; // a scan whose id is no longer current was dropped for the sample: ignore it
    let slowTimer = null;

    function hideSlow() {
      clearTimeout(slowTimer);
      slowTimer = null;
      slowNote.classList.add("hidden");
    }
    function showSlow() {
      slowNote.replaceChildren(
        "The free server is slow: a scan can take a minute or more after it has been idle. ",
        el("button", { class: "linklike", type: "button", text: "Try sample data", onclick: dropForSample }),
        " to see results now.");
      slowNote.classList.remove("hidden");
    }
    /** Leaves the running scan (its answer is ignored when it comes) and loads the sample. */
    function dropForSample() {
      scanId += 1;
      hideSlow();
      setRunning(false);
      useSample();
    }

    function jdText() {
      return jdBox.classList.contains("hidden") ? "" : jd.value.trim();
    }
    function jdTooLong() {
      return jdText().length > MAX_JD_CHARS;
    }
    function refresh() {
      const n = jd.value.trim().length;
      counter.textContent = `${n.toLocaleString("en-US")} / ${MAX_JD_CHARS.toLocaleString("en-US")}`;
      counter.classList.toggle("over", n > MAX_JD_CHARS);
      run.disabled = running || !file || jdTooLong();
      sample.disabled = running;
      input.disabled = jd.disabled = jdToggle.disabled = running;
      zone.classList.toggle("disabled", running);
      zone.setAttribute("aria-disabled", String(running));
    }

    function button(text, action, cls) {
      return el("button", { class: `mini ${cls || ""}`, type: "button", text, onclick: action });
    }
    function showError(error) {
      if (hooks && hooks.failed) hooks.failed(error);
      const code = error.code || "internal";
      const actions = [];
      if (FILE_CODES.has(code)) {
        actions.push(button("Choose another file", () => input.click(), "primary"));
      } else {
        const again = button("Try again", () => start(), "primary");
        actions.push(again);
        if (code === "rate_limited" && error.retryAfter > 0) countdown(again, error.retryAfter);
      }
      if (SAMPLE_CODES.has(code)) actions.push(button("Use sample data", useSample));
      log.fail(error, actions);
      actions[0].focus();
    }
    function countdown(btn, seconds) {
      let left = Math.ceil(seconds);
      btn.disabled = true;
      const show = () => { btn.textContent = left > 0 ? `Try again in ${left}s` : "Try again"; };
      show();
      const timer = setInterval(() => {
        left -= 1;
        show();
        if (left <= 0) { clearInterval(timer); btn.disabled = false; }
      }, 1000);
    }

    function pick(chosen) {
      if (!chosen || running) return;
      const problem = checkFile(chosen);
      if (problem) {
        file = null;
        prompt.textContent = "> drop your resume here or click to browse";
        refresh();
        log.open();
        showError(problem);
        return;
      }
      file = chosen;
      prompt.textContent = `> ${chosen.name} · ${size(chosen.size)} loaded`;
      logPanel.classList.add("hidden");
      refresh();
      run.focus();
    }

    async function start() {
      if (running || !file) return;
      const sent = jdText();
      const id = ++scanId;
      const current = () => id === scanId;
      setRunning(true);
      refresh();
      log.start();
      if (hooks && hooks.started) hooks.started({ live: true });
      log.step(`uploading resume (${size(file.size)})...`);
      slowTimer = setTimeout(() => { if (current()) showSlow(); }, SLOW_AFTER_MS);
      try {
        const result = await analyze(file, sent, {
          step(message, data) {
            if (!current()) return;
            log.step(message);
            if (hooks && hooks.step) hooks.step(data || { message });
          },
          notice(message) { if (current()) log.notice(message); },
        });
        if (!current()) return;
        hideSlow();
        if (!result.matches.length) {
          throw new ApiError("No job could be scored: none of them lists a skill found on your resume.", "no_matches");
        }
        log.done(`done: ${result.matches.length} ${result.matches.length === 1 ? "job" : "jobs"} ranked`);
        const how = { live: true, jdSent: Boolean(sent) };
        if (hooks && hooks.finished) hooks.finished(result, how);
        await pause();
        onDone(result, how);
        setRunning(false);
      } catch (e) {
        if (!current()) return;
        hideSlow();
        setRunning(false);
        refresh();
        showError(e instanceof ApiError ? e : new ApiError("Something went wrong in the page. Try again.", "internal"));
      }
    }

    async function useSample() {
      if (running) return;
      setRunning(true);
      refresh();
      log.start();
      if (hooks && hooks.started) hooks.started({ live: false });
      log.step("loading sample data...");
      try {
        const data = await loadMock();
        log.done("done: sample results");
        const how = { live: false, jdSent: false };
        if (hooks && hooks.finished) hooks.finished(data, how);
        await pause();
        onDone(data, how);
        setRunning(false);
      } catch (e) {
        setRunning(false);
        refresh();
        showError(e instanceof ApiError ? e : new ApiError("Could not load the sample data. Try again.", "internal"));
      }
    }

    input.addEventListener("change", () => { pick(input.files[0]); input.value = ""; });
    zone.addEventListener("keydown", (e) => {
      if ((e.key === "Enter" || e.key === " ") && !running) { e.preventDefault(); input.click(); }
    });
    ["dragenter", "dragover"].forEach((t) => zone.addEventListener(t, (e) => {
      e.preventDefault();
      if (!running) zone.classList.add("over");
    }));
    ["dragleave", "drop"].forEach((t) => zone.addEventListener(t, (e) => { e.preventDefault(); zone.classList.remove("over"); }));
    zone.addEventListener("drop", (e) => pick(e.dataTransfer.files[0]));
    jdToggle.addEventListener("click", () => {
      const open = jdBox.classList.toggle("hidden") === false;
      jdToggle.setAttribute("aria-expanded", String(open));
      jdToggle.firstChild.textContent = open ? "− Target a specific job " : "+ Target a specific job ";
      if (open) jd.focus();
      refresh();
    });
    jd.addEventListener("input", refresh);
    run.addEventListener("click", start);
    sample.addEventListener("click", useSample);

    root.append(
      el("div", { class: "label" }, ["[ ", el("b", { text: "INPUT" }), " ]"]),
      title, lede,
      el("div", { class: "label field" }, ["[ ", el("b", { text: "RESUME" }), " ] required"]),
      zone,
      jdToggle, jdBox,
      el("div", { class: "buttons" }, [run, sample, sampleHint]),
      slowNote,
      logPanel
    );
    refresh();
  }

  window.SS = Object.assign(window.SS || {}, { buildUpload: build });
})();
