/* Bullet rewriter. A scan returns each job's 1-3 most relevant bullets as written; "Tailor my
   bullets" sends only those to POST /api/rewrite, once per job (the answer is kept in memory for
   this result, and a request in flight is shared). If the LLM is busy or unavailable, only this
   panel says so, with a retry button.
   A tailored bullet shows original (dim) vs suggested (bright), copy, accept/reject, and its
   status: REWORDED; or, shown once with nothing to accept, ALREADY RELEVANT (the only rewording
   would have swapped a word) or KEPT AS WRITTEN (none passed the checks, or the LLM gave up).
   In demo mode (no LLM provider), and for the sample data on any server, the button shows saved
   EXAMPLE OUTPUT instead (data/example_rewrites.json): for the sample data, rewrites written for
   its fictional resume; on a demo server, real rewrites of a fictional resume from one run. All
   passed the checks. It makes no API call and sends nothing. */
(function () {
  const { el, store } = window.SS;
  const inFlight = new Map(); // "jobId" -> { state, promise }: one request per job at a time
  const showingExample = new WeakMap(); // state -> Set of job ids whose example is open
  let examplesAsked = null;

  /** The saved example rewrites, fetched once (a static file: no API call, nothing sent). */
  function loadExamples() {
    examplesAsked = examplesAsked || fetch("data/example_rewrites.json")
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      })
      .catch((e) => {
        examplesAsked = null;
        throw e;
      });
    return examplesAsked;
  }

  function opened(state) {
    if (!showingExample.has(state)) showingExample.set(state, new Set());
    return showingExample.get(state);
  }

  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch (e) {
      const ta = el("textarea", { style: "position:fixed;opacity:0", "aria-hidden": "true" });
      ta.value = text;
      document.body.append(ta);
      ta.select();
      let ok = false;
      try { ok = document.execCommand("copy"); } catch (err) { ok = false; }
      ta.remove();
      return ok;
    }
  }

  /** decisions: shared {key: "accepted" | "rejected"} so choices survive switching jobs/tabs. */
  function item(jobId, i, b, decisions) {
    const key = `${jobId}:${i}`;
    const card = el("div", { class: "item bullet fade-in" });
    const copy = el("button", { class: "mini", type: "button", text: "Copy" });
    copy.addEventListener("click", async () => {
      const ok = await copyText(b.suggested);
      copy.textContent = ok ? "Copied" : "Copy failed";
      setTimeout(() => { copy.textContent = "Copy"; }, 1500);
    });

    function toggle(kind) {
      decisions[key] = decisions[key] === kind ? undefined : kind;
      paint();
    }
    const accept = el("button", { class: "mini accept", type: "button", text: "Accept", onclick: () => toggle("accepted") });
    const reject = el("button", { class: "mini reject", type: "button", text: "Reject", onclick: () => toggle("rejected") });

    function paint() {
      const d = decisions[key];
      card.dataset.state = d || "pending";
      accept.setAttribute("aria-pressed", String(d === "accepted"));
      reject.setAttribute("aria-pressed", String(d === "rejected"));
    }

    if (b.suggested === b.original) {
      const relevant = b.status === "relevant";
      card.classList.add(relevant ? "relevant" : "kept");
      card.append(
        el("div", { class: `label tag ${relevant ? "relevant" : "kept"}` },
          ["[ ", el("b", { text: relevant ? "ALREADY RELEVANT" : "KEPT AS WRITTEN" }), " ]"]),
        el("p", { class: "sugg", text: b.original }),
        el("div", { class: "sug", text: b.reason }),
        el("div", { class: "actions" }, [copy])
      );
      return card;
    }
    card.append(
      el("div", { class: "label" }, ["ORIGINAL"]),
      el("div", { class: "orig", text: b.original }),
      el("div", { class: "label tag" }, ["[ ", el("b", { text: "REWORDED" }), " ] from your resume"]),
      el("p", { class: "sugg", text: b.suggested }),
      el("div", { class: "sug", text: b.reason }),
      el("div", { class: "actions" }, [copy, el("span", { class: "spacer" }), accept, reject])
    );
    paint();
    return card;
  }

  function untailored(b) {
    return el("div", { class: "item bullet original" }, [
      el("div", { class: "label" }, ["AS WRITTEN"]),
      el("p", { class: "sugg", text: b.original }),
    ]);
  }

  /** The sample data, not a live scan: its bullets get saved examples, never an LLM request. */
  function isSample(state) {
    return Boolean(state.how && state.how.live === false);
  }

  /** A saved example: the sample resume's bullet and its rewrite, to read and copy only. A line
      that could only be reordered is shown once, labelled ALREADY RELEVANT. */
  function example(b) {
    if (b.suggested === b.original) {
      return el("div", { class: "item bullet sample-output relevant fade-in" }, [
        el("div", { class: "label tag relevant" }, ["[ ", el("b", { text: "ALREADY RELEVANT" }), " ] sample resume"]),
        el("p", { class: "sugg", text: b.original }),
        el("div", { class: "sug", text: b.reason }),
      ]);
    }
    const copy = el("button", { class: "mini", type: "button", text: "Copy" });
    copy.addEventListener("click", async () => {
      const ok = await copyText(b.suggested);
      copy.textContent = ok ? "Copied" : "Copy failed";
      setTimeout(() => { copy.textContent = "Copy"; }, 1500);
    });
    return el("div", { class: "item bullet sample-output fade-in" }, [
      el("div", { class: "label" }, ["ORIGINAL · sample resume"]),
      el("div", { class: "orig", text: b.original }),
      el("div", { class: "label tag sample-output" }, ["[ ", el("b", { text: "EXAMPLE OUTPUT" }), " ]"]),
      el("p", { class: "sugg", text: b.suggested }),
      el("div", { class: "sug", text: b.reason }),
      el("div", { class: "actions" }, [copy]),
    ]);
  }

  /** Demo mode's panel for one job: its saved example output, or why there is none. */
  function demoExample(box, m, state, paint) {
    const status = el("p", { class: "tailor-status", role: "status", "aria-live": "polite", text: "Loading the example..." });
    box.replaceChildren(status);
    loadExamples().then((saved) => {
      const sample = isSample(state);
      const job = (sample ? saved.sample.jobs : saved.jobs)[m.job_id];
      const back = el("button", { class: "btn ghost", type: "button", text: "Show my bullets as written",
        onclick: () => { opened(state).delete(m.job_id); paint(); } });
      if (!job) {
        status.textContent = sample
          ? "No example output is saved for this job: the sample resume has no bullets that match it."
          : `No example output is saved for this job. Examples cover the ${Object.keys(saved.jobs).length} ` +
            "jobs that best fit the sample resume.";
        box.append(el("div", { class: "tailor-row" }, [back]));
        return;
      }
      status.textContent = "";
      box.replaceChildren(
        el("p", { class: "example-note", text: sample
          ? "Example output: rewrites of the fictional sample resume's bullets for this job, written for the sample " +
            "data and checked with the same rules as live rewrites. Nothing is sent anywhere."
          : `Example output: a real ${saved.provider} (${saved.model}) rewrite of the ` +
            `fictional sample resume's bullets for this job, saved on ${saved.made} after passing the same checks. ` +
            "A line it could only reorder is shown as already relevant. Demo mode sends nothing anywhere." }),
        ...job.bullets.map(example),
        el("div", { class: "tailor-row" }, [back]));
    }, () => {
      status.textContent = "The example output could not be loaded. Try again.";
      opened(state).delete(m.job_id);
    });
  }

  /** One job's tailoring: shared by every panel for it while the request runs. */
  function request(state, m) {
    const running = inFlight.get(m.job_id);
    if (running && running.state === state) return running.promise;
    const promise = window.SS.rewrite(m)
      .then((answer) => {
        store.setTailored(state, m.job_id, answer.bullets);
        return answer.bullets;
      })
      .finally(() => { if (inFlight.get(m.job_id) && inFlight.get(m.job_id).promise === promise) inFlight.delete(m.job_id); });
    inFlight.set(m.job_id, { state, promise });
    return promise;
  }

  /** The bullet list and, while untailored, the button that tailors it. Returns one element. */
  function build(m, state) {
    const box = el("div", { class: "bullet-list" });
    const paint = () => {
      const bullets = store.bulletsOf(m);
      box.replaceChildren();
      if (!bullets.length) {
        box.append(el("div", { class: "empty", text: "No bullets on your resume match this role." }));
        return;
      }
      if (!bullets.some((b) => b.status === "original")) {
        box.append(...bullets.map((b, i) => item(m.job_id, i, b, state.decisions)));
        return;
      }
      if (opened(state).has(m.job_id)) {
        demoExample(box, m, state, paint);
        return;
      }
      const count = bullets.length;
      const button = el("button", { class: "btn solid tailor", type: "button",
        text: count === 1 ? "Tailor my bullet" : "Tailor my bullets" });
      const note = el("p", { class: "tailor-note", text: `Sends only these ${count} ${count === 1 ? "line" : "lines"} to the LLM provider.` });
      const status = el("p", { class: "tailor-status", role: "status", "aria-live": "polite" });
      const problem = el("div", { class: "tailor-error hidden", role: "alert" });
      const sample = isSample(state);
      const provider = window.SS.loadProvider();
      if (sample) note.textContent = "Sample data: shows saved example output. Nothing is sent.";
      else provider.then((info) => {
        if (!info.sends_resume) {
          note.textContent = "Demo mode: shows saved example output from a real run. Nothing is sent.";
        } else {
          note.textContent = `Sends only these ${count} ${count === 1 ? "line" : "lines"} to ${info.name}` +
            `${info.model ? ` (${info.model})` : ""}, nothing else from your resume.`;
        }
      }, () => {});

      /** Demo mode (known only once the provider has answered) shows the saved example instead. */
      function go() {
        button.disabled = true;
        if (sample) {
          opened(state).add(m.job_id);
          paint();
          return;
        }
        provider.then((info) => info.sends_resume, () => true).then((live) => {
          if (live) return tailorNow();
          opened(state).add(m.job_id);
          paint();
        });
      }

      function tailorNow() {
        button.disabled = true;
        button.textContent = "Tailoring...";
        box.setAttribute("aria-busy", "true");
        problem.classList.add("hidden");
        status.textContent = "Rewording for this job. The rest of the page keeps working.";
        request(state, m).then(() => {
          box.removeAttribute("aria-busy");
          if (box.isConnected) paint();
        }, (e) => {
          box.removeAttribute("aria-busy");
          status.textContent = "";
          button.disabled = false;
          button.textContent = count === 1 ? "Tailor my bullet" : "Tailor my bullets";
          const capped = e.code === "daily_cap"; // retrying today cannot help
          if (capped) button.disabled = true;
          problem.replaceChildren(
            el("p", { text: `✗ ${e.message || "Could not reword your bullets."}` }),
            el("p", { class: "dim", text: "Your bullets are shown as written. Nothing else on the page is affected." }),
            ...(capped ? [] : [el("button", { class: "btn ghost", type: "button", text: "Retry", onclick: tailorNow })]));
          problem.classList.remove("hidden");
        });
      }
      button.addEventListener("click", go);
      box.append(...bullets.map(untailored), el("div", { class: "tailor-row" }, [button, note]), status, problem);
      if (inFlight.has(m.job_id) && inFlight.get(m.job_id).state === state) tailorNow(); // still running from a visit before
    };
    paint();
    return box;
  }

  window.SS = Object.assign(window.SS || {}, { buildBullets: build });
})();
