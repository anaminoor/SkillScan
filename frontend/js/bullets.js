/* Bullet rewriter. A scan returns each job's 1-3 most relevant bullets as written; "Tailor my
   bullets" sends only those to POST /api/rewrite, once per job (the answer is kept in memory for
   this result, and a request in flight is shared). If the AI is busy or unavailable, only this
   panel says so, with a retry button.
   A tailored bullet shows original (dim) vs suggested (bright), copy, accept/reject, and its
   status: REWORDED; or, shown once with nothing to accept, ALREADY RELEVANT (the only rewording
   would have swapped a word) or KEPT AS WRITTEN (none passed the checks, or the AI gave up). */
(function () {
  const { el, store } = window.SS;
  const inFlight = new Map(); // "jobId" -> { state, promise }: one request per job at a time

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
      const count = bullets.length;
      const button = el("button", { class: "btn solid tailor", type: "button",
        text: count === 1 ? "Tailor my bullet" : "Tailor my bullets" });
      const note = el("p", { class: "tailor-note", text: `Sends only these ${count} ${count === 1 ? "line" : "lines"} to the AI provider.` });
      const status = el("p", { class: "tailor-status", role: "status", "aria-live": "polite" });
      const problem = el("div", { class: "tailor-error hidden", role: "alert" });
      window.SS.loadProvider().then((info) => {
        if (!info.sends_resume) {
          button.disabled = true;
          note.textContent = "Tailoring needs an AI provider, and this server runs in demo mode.";
        } else {
          note.textContent = `Sends only these ${count} ${count === 1 ? "line" : "lines"} to ${info.name}` +
            `${info.model ? ` (${info.model})` : ""}, nothing else from your resume.`;
        }
      }, () => {});

      function go() {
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
          const retry = el("button", { class: "btn ghost", type: "button", text: "Retry", onclick: go });
          problem.replaceChildren(
            el("p", { text: `✗ ${e.message || "Could not reword your bullets."}` }),
            el("p", { class: "dim", text: "Your bullets are shown as written. Nothing else on the page is affected." }),
            retry);
          problem.classList.remove("hidden");
        });
      }
      button.addEventListener("click", go);
      box.append(...bullets.map(untailored), el("div", { class: "tailor-row" }, [button, note]), status, problem);
      if (inFlight.has(m.job_id) && inFlight.get(m.job_id).state === state) go(); // still running from a visit before
    };
    paint();
    return box;
  }

  window.SS = Object.assign(window.SS || {}, { buildBullets: build });
})();
