/* Live scan radar for the Scan page. It moves only on real events: the server's step events (each
   with a stage and a count) and the result. The sweep says "running" and nothing more: there is no
   progress bar, and nothing appears that an event did not report.

     parse            the centre pulses (resume read)
     skills, N        N green blips near the centre
     pasted, N        one blue dot: your job
     jobs, N          N dim dots in the outer band
     analyze, rewrite the status line only
     result           blips take your skills' names; matched skills brighten; ranked jobs light up,
                      nearer the centre the higher the score; the top gaps pulse red
     failure          the sweep stops, [ STOPPED ]

   The drawing is aria-hidden: the log beside it is the accessible record of the same events. */
(function () {
  const { el, svg, clear, roadmap, isYours } = window.SS;

  const C = 200, R = 180; // centre and radius, in viewBox units
  const GOLDEN = 137.508; // degrees: spreads dots evenly without a pattern
  const MAX_SKILLS = 48, MAX_JOBS = 120, MAX_LABELS = 10, MAX_GAPS = 6;
  const SKILL_BAND = [0.12, 0.46], JOB_BAND = [0.56, 0.95];

  function polar(deg, frac) {
    const rad = (deg * Math.PI) / 180;
    return [C + Math.sin(rad) * R * frac, C - Math.cos(rad) * R * frac];
  }
  /** The i-th of n positions in a band: golden-angle spiral, even by area. */
  function spot(i, n, band, turn) {
    const frac = band[0] + (band[1] - band[0]) * Math.sqrt((i + 0.5) / Math.max(n, 1));
    return { deg: (i * GOLDEN + (turn || 0)) % 360, frac };
  }
  function place(g, deg, frac) {
    const [x, y] = polar(deg, frac);
    g.style.transform = `translate(${x.toFixed(1)}px, ${y.toFixed(1)}px)`;
    g.dataset.x = x;
  }
  /** A hover title for a dot. */
  function titled(g, text) {
    const t = svg("title", {});
    t.textContent = text;
    g.append(t);
  }
  const MAX_LABEL = 14; // characters; a longer name is cut short (its dot's title has it whole)

  /** A name beside a dot, on the side away from the centre. */
  function label(g, text) {
    const right = Number(g.dataset.x) >= C;
    const t = svg("text", { x: right ? 8 : -8, y: 4, "text-anchor": right ? "start" : "end" });
    t.textContent = text.length > MAX_LABEL ? `${text.slice(0, MAX_LABEL - 1)}…` : text;
    g.append(t);
  }

  function build() {
    const drawing = svg("svg", { viewBox: "-50 -10 500 420", class: "scan-radar-svg", "aria-hidden": "true", focusable: "false" });
    const grid = svg("g", { class: "grid" });
    [1, 0.75, 0.5, 0.25].forEach((f) => grid.append(svg("circle", { cx: C, cy: C, r: R * f })));
    grid.append(svg("path", { d: `M${C} ${C - R}V${C + R}M${C - R} ${C}H${C + R}` }));
    const sweep = svg("g", { class: "sweep" });
    for (let i = 0; i < 10; i++) {
      const [x0, y0] = polar(-(i + 1) * 5, 1), [x1, y1] = polar(-i * 5, 1);
      sweep.append(svg("path", {
        d: `M${C} ${C}L${x0.toFixed(1)} ${y0.toFixed(1)}A${R} ${R} 0 0 1 ${x1.toFixed(1)} ${y1.toFixed(1)}Z`,
        "fill-opacity": (0.3 * (1 - i / 10)).toFixed(3),
      }));
    }
    sweep.append(svg("line", { x1: C, y1: C, x2: C, y2: C - R, class: "edge" }));
    const jobs = svg("g", { class: "jobs" });
    const skills = svg("g", { class: "skills" });
    const gaps = svg("g", { class: "gaps" });
    const core = svg("circle", { cx: C, cy: C, r: 5, class: "core" });
    drawing.append(grid, sweep, jobs, skills, gaps, core);

    const state = el("b", { text: "IDLE" });
    const detail = el("span", { class: "detail", text: "waiting for a resume" });
    const status = el("div", { class: "label radar-status", "aria-hidden": "true" }, ["[ ", state, " ] ", detail]);
    const view = el("a", { class: "btn solid view-results hidden", href: "#/results", text: "View results →" });
    const node = el("aside", { class: "scan-radar panel idle", "aria-label": "Scan radar" }, [
      el("div", { class: "label radar-title", "aria-hidden": "true" }, ["[ ", el("b", { text: "LIVE RADAR" }), " ]"]),
      drawing, status, view,
    ]);

    let running = false;
    const counts = { skills: 0, jobs: 0 };

    function say(name, text, tone) {
      state.textContent = name;
      detail.textContent = text;
      status.dataset.tone = tone || "";
    }
    function counted() {
      const parts = [];
      if (counts.skills) parts.push(`${counts.skills} ${counts.skills === 1 ? "skill" : "skills"}`);
      if (counts.jobs) parts.push(`${counts.jobs} jobs`);
      return parts.join(" · ");
    }
    function dot(layer, cls, deg, frac, delay) {
      const g = svg("g", { class: `dot ${cls}` });
      place(g, deg, frac);
      g.append(svg("circle", { r: cls.includes("skill") ? 4 : 3 }));
      if (delay) g.style.animationDelay = `${delay}ms`;
      layer.append(g);
      return g;
    }
    function addSkills(n) {
      clear(skills);
      const shown = Math.min(n, MAX_SKILLS);
      for (let i = 0; i < shown; i++) {
        const { deg, frac } = spot(i, shown, SKILL_BAND);
        dot(skills, "skill", deg, frac, i * 45);
      }
    }
    function addJobs(n) { // keeps a pasted job's dot
      [...jobs.children].forEach((c) => { if (!c.dataset.keep) c.remove(); });
      const shown = Math.min(n, MAX_JOBS);
      for (let i = 0; i < shown; i++) {
        const { deg, frac } = spot(i, shown, JOB_BAND, 20);
        dot(jobs, "job", deg, frac, Math.min(i * 12, 900));
      }
    }
    function pulseCore() {
      core.classList.remove("pulse");
      void core.getBoundingClientRect(); // restart the animation
      core.classList.add("pulse");
    }

    function reset() {
      running = false;
      counts.skills = counts.jobs = 0;
      [jobs, skills, gaps].forEach(clear);
      node.classList.remove("running", "done", "stopped");
      node.classList.add("idle");
      view.classList.add("hidden");
      say("IDLE", "waiting for a resume");
    }

    return {
      node,
      reset,
      start(how) {
        reset();
        running = true;
        node.classList.remove("idle");
        node.classList.add("running");
        say("SCANNING", how && how.live === false ? "loading the sample" : "uploading your resume");
      },
      step(data) {
        if (!running || !data) return;
        const n = Number.isFinite(data.count) ? data.count : 0;
        switch (data.stage) {
          case "parse":
            pulseCore();
            say("SCANNING", "resume read");
            break;
          case "skills":
            counts.skills = n;
            addSkills(n);
            say("SCANNING", counted());
            break;
          case "pasted": {
            const g = dot(jobs, "pasted", 330, 0.78, 0);
            g.dataset.keep = "1";
            break;
          }
          case "jobs":
            counts.jobs = n;
            addJobs(n);
            say("SCANNING", counted());
            break;
          case "analyze":
            say("ANALYZING", `top ${n} jobs · ${counted()}`);
            break;
          case "rewrite":
            say("REWORDING", "your bullets for each job");
            break;
          default:
            break;
        }
      },
      /** The result: real names, real scores, real gaps. */
      result(data, how) {
        running = false;
        node.classList.remove("idle", "running");
        node.classList.add("done");
        const names = data.resume_skills.slice(0, MAX_SKILLS);
        const matched = new Set();
        data.matches.forEach((m) => {
          m.matched_skills.forEach((s) => matched.add(s.toLowerCase()));
          m.partial_skills.forEach((p) => matched.add(p.via.toLowerCase()));
        });
        if (skills.children.length !== names.length) addSkills(names.length);
        // Matched skills first, so the ones that count get the labels.
        const order = [...names].sort((a, b) => matched.has(b.toLowerCase()) - matched.has(a.toLowerCase()));
        [...skills.children].forEach((g, i) => {
          const name = order[i];
          g.classList.add(matched.has(name.toLowerCase()) ? "lit" : "unlit");
          titled(g, name);
          if (i < MAX_LABELS) label(g, name);
        });

        // Ranked jobs move in along their own angle, nearer the centre the higher the score.
        // (The dots stand for jobs in general: which dot becomes which job means nothing.)
        const ranked = data.matches;
        const others = ranked.filter((m) => !isYours(m));
        const dots = [...jobs.children].filter((c) => !c.dataset.keep);
        for (let i = dots.length; i < others.length; i++) {
          const { deg, frac } = spot(i, others.length, JOB_BAND, 20);
          dots.push(dot(jobs, "job", deg, frac, 0));
        }
        let k = 0;
        ranked.forEach((m) => {
          let g, deg;
          if (isYours(m)) {
            g = jobs.querySelector(".pasted") || dot(jobs, "pasted", 330, 0.78, 0);
            deg = 330;
          } else {
            g = dots[k];
            deg = spot(k, others.length, JOB_BAND, 20).deg;
            k += 1;
          }
          place(g, deg, 0.95 - (m.score / 100) * 0.45);
          g.classList.add("match", m.score >= 70 ? "hi" : m.score >= 45 ? "mid" : "lo");
          titled(g, `${m.title}: ${m.score}`);
        });

        clear(gaps);
        const top = roadmap(ranked).slice(0, MAX_GAPS);
        top.forEach((gap, i) => {
          const share = gap.jobs.length / ranked.length;
          const g = dot(gaps, "gap", 60 + i * (360 / Math.max(top.length, 1)), 0.8 - share * 0.4, 400 + i * 120);
          label(g, gap.skill);
          titled(g, `${gap.skill}: missing for ${gap.jobs.length} of ${ranked.length} jobs`);
        });

        const best = ranked.reduce((a, b) => (b.score > a.score ? b : a), ranked[0]);
        say("DONE", `${ranked.length} ${ranked.length === 1 ? "job" : "jobs"} ranked · best ${best.score}` +
          (how && how.live === false ? " · sample" : ""), "ok");
        view.classList.remove("hidden");
      },
      fail() {
        if (!running) return;
        running = false;
        node.classList.remove("running");
        node.classList.add("stopped");
        say("STOPPED", "see the log", "bad");
      },
    };
  }

  window.SS = Object.assign(window.SS || {}, { buildScanRadar: build });
})();
