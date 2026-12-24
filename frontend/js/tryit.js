/* Home's "Try it" strip (DESIGN.md, Motion, Home): switch skills on and off and watch three
   sample jobs from mock_data.json rescore at once, in the browser, with the app's own formula.
   SS.tryIt() returns the section; it fills in when the sample data arrives. */
(function () {
  const { el, svg, tag, WEIGHTS, loadMock } = window.SS;

  const SKILLS = ["Python", "PyTorch", "SQL", "Pandas", "Git", "Docker", "Linux", "AWS"];
  const START = ["Python", "SQL", "Pandas", "Git"];
  const JOBS = ["j_101", "j_102", "j_107"]; // ML Engineer Intern, Backend Developer (Python), DevOps Engineer
  const RING_R = 52, CIRC = 2 * Math.PI * RING_R;

  /** A job's score for a set of skills (lower case), as analyzer.score_skills: the weighted share of
      its required skills held, rounded half up in whole numbers. It leaves out the half credit for a
      related skill, which none of these chips earns for these jobs (test_frontend checks every
      combination against the analyzer). */
  function score(required, have) {
    let total = 0, halves = 0;
    for (const r of required) {
      const w = WEIGHTS[r.importance];
      total += w;
      if (have.has(r.skill.toLowerCase())) halves += 2 * w;
    }
    return Math.floor((100 * halves + total) / (2 * total));
  }

  const tone = (s) => (s >= 70 ? "hi" : s >= 45 ? "mid" : "lo"); // as SS.ring

  function tryIt() {
    const have = new Set(START.map((s) => s.toLowerCase()));
    let jobs = [];

    const chips = SKILLS.map((s) => {
      const b = el("button", { type: "button", class: "chip try-chip", "aria-pressed": String(have.has(s.toLowerCase())) }, [s]);
      b.addEventListener("click", () => {
        const key = s.toLowerCase();
        have.has(key) ? have.delete(key) : have.add(key);
        b.setAttribute("aria-pressed", String(have.has(key)));
        update();
      });
      return b;
    });

    const arc = svg("circle", { cx: 60, cy: 60, r: RING_R, class: "arc", "stroke-dasharray": CIRC.toFixed(1), "stroke-dashoffset": CIRC.toFixed(1) });
    const ringSvg = svg("svg", { viewBox: "0 0 120 120", "aria-hidden": "true", focusable: "false" });
    ringSvg.append(svg("circle", { cx: 60, cy: 60, r: RING_R, class: "track" }), arc);
    const ringNum = el("span", { class: "try-num", "aria-hidden": "true", text: "--" });
    const ring = el("div", { class: "try-ring" }, [ringSvg, ringNum]);
    const bestName = el("p", { class: "try-best", "aria-hidden": "true", text: "Loading the sample jobs…" });
    const status = el("p", { class: "sr-only", role: "status", "aria-live": "polite" });
    const list = el("ul", { class: "try-jobs" }, JOBS.map(() => el("li", { class: "try-job panel placeholder" })));

    function card(job) {
      const n = el("span", { class: "try-score", "aria-hidden": "true" });
      const bar = el("span", { class: "fill" });
      const pills = job.required_skills.map((r) =>
        el("span", { class: `pill imp-${r.importance}`, "data-skill": r.skill.toLowerCase(), title: `${r.importance} importance` }, [r.skill]));
      const sr = el("span", { class: "sr-only" });
      const li = el("li", { class: "try-job panel" }, [
        el("div", { class: "try-job-head" }, [
          el("div", {}, [el("h3", { text: job.title }), el("p", { class: "company", text: job.company })]),
          n,
        ]),
        el("span", { class: "try-bar", "aria-hidden": "true" }, [bar]),
        el("div", { class: "pills", "aria-hidden": "true" }, pills),
        sr,
      ]);
      return { job, li, n, bar, pills, sr };
    }

    function update() {
      if (!jobs.length) return;
      let best = null;
      for (const c of jobs) {
        const s = score(c.job.required_skills, have);
        c.score = s;
        c.n.textContent = String(s);
        c.n.className = `try-score ${tone(s)}`;
        c.bar.style.transform = `scaleX(${s / 100})`;
        c.bar.className = `fill ${tone(s)}`;
        const held = c.job.required_skills.filter((r) => have.has(r.skill.toLowerCase()));
        c.pills.forEach((p) => p.classList.toggle("on", have.has(p.dataset.skill)));
        const missing = c.job.required_skills.filter((r) => !have.has(r.skill.toLowerCase())).map((r) => r.skill);
        c.sr.textContent = `Score ${s} out of 100. Has ${held.length} of ${c.job.required_skills.length} skills.` +
          (missing.length ? ` Missing: ${missing.join(", ")}.` : "");
        if (!best || s > best.score) best = c;
      }
      jobs.forEach((c) => c.li.classList.toggle("best", c === best));
      arc.setAttribute("stroke-dashoffset", (CIRC * (1 - best.score / 100)).toFixed(1));
      ring.className = `try-ring ${tone(best.score)}`;
      ringNum.textContent = String(best.score);
      bestName.textContent = `Best: ${best.job.title}`;
      status.textContent = `Best match: ${best.job.title}, ${best.score} out of 100.`;
    }

    loadMock().then((data) => {
      const byId = new Map(data.matches.map((m) => [m.job_id, m]));
      jobs = JOBS.map((id) => byId.get(id)).filter(Boolean).map(card);
      if (!jobs.length) throw new Error("no sample jobs");
      list.replaceChildren(...jobs.map((c) => c.li));
      update();
    }).catch(() => {
      bestName.textContent = "The sample jobs could not load. Try reloading the page.";
    });

    return el("section", { class: "block tryit", "aria-labelledby": "try-title" }, [
      tag("TRY IT", "no upload needed"),
      el("h2", { id: "try-title", text: "Switch a skill on, watch the jobs rescore" }),
      el("p", { class: "try-lede", text: "Pick the skills you have. Each job is scored the way a real scan scores it: " +
        "the weighted share of its required skills you hold, where high importance counts 3, medium 2 and low 1." }),
      el("div", { class: "try-grid" }, [
        el("div", { class: "try-left panel" }, [
          el("div", { class: "try-chips", role: "group", "aria-label": "Your skills" }, chips),
          el("div", { class: "try-result" }, [ring, el("div", {}, [el("span", { class: "label", text: "BEST MATCH" }), bestName])]),
        ]),
        el("div", { class: "try-right" }, [tag("SAMPLE JOBS", "from the demo data"), list]),
      ]),
      el("div", { class: "try-end" }, [el("a", { class: "btn solid", href: "#/scan", text: "Scan your real resume" })]),
      status,
    ]);
  }

  window.SS = Object.assign(window.SS || {}, { tryIt, sampleScore: score });
})();
