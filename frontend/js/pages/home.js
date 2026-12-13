/* Home (#/): hero with the radar, the stats band, how it works, features, privacy. */
(function () {
  const { el, ring, svg, sectionHead, getStatus, useSample, newScan, motion } = window.SS;

  const CANDIDATES = 10; // the closest jobs a scan scores (backend/analyzer.py CANDIDATE_JOBS)
  const REWRITE_CHECKS = 4; // the never-invent checks on every rewrite (About page)

  const SWEEP_S = 6; // one turn of the radar, as in pages.css
  // Blips: angle clockwise from the top, distance from the centre (0-1). ok = on the resume, gap = missing.
  const BLIPS = [
    { skill: "Python", a: 34, r: 0.56, ok: true },
    { skill: "Docker", a: 72, r: 0.8, ok: false },
    { skill: "SQL", a: 118, r: 0.66, ok: true },
    { skill: "AWS", a: 162, r: 0.36, ok: false },
    { skill: "Git", a: 206, r: 0.5, ok: true },
    { skill: "Kubernetes", a: 248, r: 0.78, ok: false },
    { skill: "PyTorch", a: 304, r: 0.62, ok: true },
  ];

  function radarScope() {
    const blips = BLIPS.map((b) => {
      const rad = (b.a * Math.PI) / 180;
      const x = 50 + b.r * 50 * Math.sin(rad);
      const y = 50 - b.r * 50 * Math.cos(rad);
      return el("span", {
        class: `blip ${b.ok ? "ok" : "gap"} ${x > 62 ? "flip" : ""}`,
        style: `left:${x.toFixed(2)}%;top:${y.toFixed(2)}%;--d:${((b.a / 360) * SWEEP_S).toFixed(2)}s`,
      }, [el("i"), el("span", { class: "blip-label", text: b.skill })]);
    });
    return el("div", { class: "scope-wrap" }, [
      el("div", {
        class: "scope", role: "img",
        "aria-label": "Radar sweep: green blips are skills found on a resume, red blips are skills a job still needs.",
      }, [el("div", { class: "scope-grid" }), el("div", { class: "scope-ticks" }), el("div", { class: "scope-sweep" }), ...blips, el("div", { class: "scope-core" })]),
      el("div", { class: "scope-legend", "aria-hidden": "true" }, [
        el("span", {}, [el("i", { class: "ok" }), "skill found"]),
        el("span", {}, [el("i", { class: "gap" }), "gap to close"]),
      ]),
    ]);
  }

  /** The terminal line under the buttons: typed out once the job count is known (or after a second). */
  function heroMeta() {
    const base = "PDF, DOCX or .txt · no sign-up · nothing stored";
    const said = el("span", { class: "visually-hidden" });
    const shown = el("span", { "aria-hidden": "true" });
    const write = (text) => {
      said.textContent = text;
      motion.typeOut(shown, `> ${text}`, 650);
    };
    const timeout = new Promise((r) => setTimeout(r, 1000));
    Promise.race([getStatus().catch(() => null), timeout]).then((s) => {
      write(s && s.index === "ok" && s.jobs_indexed ? `${s.jobs_indexed} jobs indexed · ${base}` : base);
    });
    return el("p", { class: "hero-meta" }, [said, shown]);
  }

  function hero() {
    const meta = heroMeta();
    return el("section", { class: "hero", "aria-labelledby": "hero-title" }, [
      el("div", { class: "hero-copy" }, [
        el("img", { class: "hero-mark", src: "assets/logo-mark.svg", alt: "", width: "128", height: "128" }),
        el("div", { class: "label" }, ["[ ", el("b", { text: "SKILL GAP RADAR" }), " ]"]),
        el("h1", { id: "hero-title" }, [el("span", { text: "Find the gap. " }), el("span", { class: "accent", text: "Close it." })]),
        el("p", {
          class: "hero-lede",
          text: "SkillScan reads your resume, ranks it against real job postings, shows the skills each job " +
            "still needs, and rewords your own bullets for it. Nothing invented, nothing stored.",
        }),
        el("div", { class: "actions-row" }, [
          el("a", { class: "btn primary", href: "#/scan", text: "Start scan", onclick: (e) => { e.preventDefault(); newScan(); } }),
          el("button", { class: "btn ghost", type: "button", text: "Try sample data", onclick: (e) => useSample(e.currentTarget) }),
        ]),
        meta,
      ]),
      el("div", { class: "hero-radar panel hud" }, [
        el("div", { class: "scope-head label" }, [el("span", {}, ["[ ", el("b", { text: "SWEEP" }), " ]"]), el("span", { text: "contacts 7" })]),
        radarScope(),
      ]),
    ]);
  }

  /** Four figures: jobs indexed (from the server), closest jobs scored, checks per rewrite, resumes stored. */
  function statsBand() {
    const jobs = el("span", { class: "band-num", text: "—" });
    getStatus().then((s) => {
      if (s.index !== "ok" || !s.jobs_indexed) return;
      jobs.dataset.count = String(s.jobs_indexed);
      jobs.textContent = String(s.jobs_indexed);
      const item = jobs.closest(".band-item");
      if (item && item.classList.contains("in")) motion.count(jobs); // already on screen: count now
    }).catch(() => {});
    const item = (num, tag, text) => el("div", { class: "band-item" }, [num, el("div", { class: "label" }, ["[ ", el("b", { text: tag }), " ]"]), el("p", { text })]);
    const fixed = (n, cls) => el("span", { class: `band-num ${cls || ""}`, "data-count": String(n), text: String(n) });
    return el("section", { class: "stats-band panel", "aria-label": "SkillScan in numbers" }, [
      item(jobs, "JOBS INDEXED", "Job postings to rank against, each listing the skills it asks for."),
      item(fixed(CANDIDATES), "SCORED PER SCAN", "The postings closest to your resume, plus one you paste."),
      item(fixed(REWRITE_CHECKS), "REWRITE CHECKS", "No new numbers, skills or words, and you stay the subject."),
      item(fixed(0, "zero"), "RESUMES STORED", "Read in memory for one analysis, then dropped."),
    ]);
  }

  const STEPS = [
    { tag: "UPLOAD", cmd: "> resume.pdf loaded",
      text: "Drop your resume: PDF, DOCX or .txt. If you have one job in mind, paste its description too." },
    { tag: "SCAN", cmd: "> ranking jobs...",
      text: "SkillScan reads your skills, finds the postings closest to your experience, and scores each one by the skills it asks for." },
    { tag: "CLOSE THE GAP", cmd: "> 3 gaps · 5 bullets",
      text: "See what each job still needs, ranked by importance with a next step, and your own bullets reworded for it." },
  ];

  function howItWorks() {
    return el("section", { class: "section", "aria-labelledby": "how-title" }, [
      sectionHead(1, "HOW IT WORKS", "Three steps, about twenty seconds", null, "how-title"),
      el("ol", { class: "steps" }, STEPS.map((s, i) =>
        el("li", { class: "step-card panel" }, [
          el("div", { class: "step-num", text: String(i + 1).padStart(2, "0") }),
          el("h3", { text: s.tag }),
          el("p", { text: s.text }),
          el("code", { class: "step-cmd", text: s.cmd }),
        ])
      )),
    ]);
  }

  // Small pictures for the feature cards: decorative, so hidden from screen readers.
  function miniRadar() {
    const s = svg("svg", { viewBox: "0 0 100 100", class: "mini-radar", "aria-hidden": "true" });
    const pts = (rs) => rs.map((r, i) => {
      const a = (i / rs.length) * 2 * Math.PI;
      return `${(50 + r * 44 * Math.sin(a)).toFixed(1)},${(50 - r * 44 * Math.cos(a)).toFixed(1)}`;
    }).join(" ");
    [1, 0.66, 0.33].forEach((r) => s.append(svg("polygon", { class: "grid", points: pts([r, r, r, r, r, r]) })));
    s.append(svg("polygon", { class: "job", points: pts([1, 1, 1, 1, 1, 1]) }));
    s.append(svg("polygon", { class: "mine", points: pts([0.95, 0.8, 0.45, 0.9, 0.3, 0.7]) }));
    return s;
  }
  function miniDiff() {
    return el("div", { class: "mini-diff", "aria-hidden": "true" }, [
      el("div", {}, [el("span", { class: "hl-ok", text: "Python" }), " pipelines, ", el("span", { class: "hl-ok", text: "SQL" }), " reports"]),
      el("div", {}, [el("span", { class: "hl-ok", text: "Python" }), ", ", el("span", { class: "hl-ok", text: "SQL" }), ", ", el("span", { class: "hl-miss", text: "Docker" })]),
    ]);
  }
  function miniBullet() {
    return el("div", { class: "mini-bullet", "aria-hidden": "true" }, [
      el("div", { class: "was", text: "Made a script for sales data" }),
      el("div", { class: "now", text: "Built a Python script to clean sales data" }),
      el("div", { class: "tag" }, ["[ ", el("b", { text: "REWORDED" }), " ] from your resume"]),
    ]);
  }

  function features() {
    const items = [
      { tag: "MATCH SCORE", visual: ring(78), text: "A 0-100 score for every job, from the skills it asks for, weighted by how much it needs them." },
      { tag: "SKILL RADAR", visual: miniRadar(), text: "Your skills against one job's requirements at a glance: matched, half credit, missing." },
      { tag: "RESUME VS JD DIFF", visual: miniDiff(), text: "Your resume beside the posting: matched phrases lit on both sides, missing requirements underlined." },
      { tag: "HONEST REWRITES", visual: miniBullet(), text: "Your own bullets reworded toward each job. Only what your resume already says: no invented tools, numbers or titles." },
    ];
    const first = items[0].visual;
    first.setAttribute("aria-hidden", "true");
    first.removeAttribute("role");
    return el("section", { class: "section", "aria-labelledby": "features-title" }, [
      sectionHead(2, "FEATURES", "What you get for each job", null, "features-title"),
      el("div", { class: "features" }, items.map((f) =>
        el("article", { class: "feature panel" }, [
          el("div", { class: "feature-visual" }, [f.visual]),
          el("h3", { class: "label" }, ["[ ", el("b", { text: f.tag }), " ]"]),
          el("p", { text: f.text }),
        ])
      )),
    ]);
  }

  function privacy() {
    const points = [
      "Your resume is read in server memory for one analysis, then dropped.",
      "It is never written to disk, logged, or put in an error message.",
      "Results live only in this browser tab: no cookies, no local storage. Reload and they are gone.",
      "To read your skills, the text is sent to the configured AI provider (Gemini or Claude) through its API.",
    ];
    return el("section", { class: "section", "aria-labelledby": "privacy-title" }, [
      el("div", { class: "privacy panel hud" }, [
        sectionHead(3, "PRIVACY", "Processed in memory, never stored.", null, "privacy-title"),
        el("ul", { class: "checks" }, points.map((p) => el("li", { text: p }))),
        el("div", { class: "actions-row" }, [
          el("a", { class: "btn primary", href: "#/scan", text: "Start scan", onclick: (e) => { e.preventDefault(); newScan(); } }),
          el("a", { class: "btn ghost", href: "#/about", text: "How scoring works" }),
        ]),
      ]),
    ]);
  }

  const page = {
    title: "",
    nav: "home",
    render() {
      return el("div", { class: "home" }, [hero(), statsBand(), howItWorks(), features(), privacy()]);
    },
  };

  window.SS = Object.assign(window.SS || {}, { homePage: page });
})();
