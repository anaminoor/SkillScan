/* Home (#/): hero with the radar, the stats band, how it works, features, privacy. */
(function () {
  const { el, ring, svg, sectionHead, getStatus, getJobs, useSample, newScan, motion, shot, icon, label, store } = window.SS;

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

  /** Two rows of the skills the indexed jobs ask for most, drifting in opposite directions. */
  function ticker() {
    const TOP = 30;
    const box = el("div", { class: "ticker" }, [el("div", { class: "ticker-skel", "aria-hidden": "true" },
      [72, 56, 96, 64, 80, 52, 88, 70, 60, 92].map((w) => el("span", { class: "skeleton", style: `width:${w}px` })))]);
    const note = el("p", { text: "The skills the indexed jobs ask for most, and how many jobs ask for each." });
    const sec = el("section", { class: "ticker-sec", "aria-labelledby": "ticker-title" }, [
      el("div", { class: "ticker-head" }, [
        el("h2", { class: "label", id: "ticker-title" }, ["[ ", el("b", { text: "MOST REQUESTED" }), " ] skills in the index"]),
        note,
      ]),
      box,
    ]);
    getJobs().then((data) => {
      const count = new Map();
      for (const j of data.jobs) for (const s of j.required_skills) count.set(s.skill, (count.get(s.skill) || 0) + 1);
      const top = [...count].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).slice(0, TOP);
      if (!top.length) { sec.remove(); return; }
      const mine = new Set(store.result ? store.result.resume_skills.map((s) => s.toLowerCase()) : []);
      if (mine.size) note.textContent = "The skills the indexed jobs ask for most, and how many ask. Lit: on your resume.";
      const chips = (list) => list.map(([s, n]) => el("li", { class: `chip tick-chip ${mine.has(s.toLowerCase()) ? "ok" : ""}` }, [
        s, el("span", { class: "n", text: `${n} ${n === 1 ? "job" : "jobs"}` }),
      ]));
      const half = Math.ceil(top.length / 2);
      const row = (list, rev) => el("div", { class: `ticker-row ${rev ? "rev" : ""}` }, [
        el("ul", { class: "ticker-track", "aria-label": "Most requested skills" }, chips(list)),
        el("ul", { class: "ticker-track dup", "aria-hidden": "true" }, chips(list)),
      ]);
      box.replaceChildren(row(top.slice(0, half), false), row(top.slice(half), true));
    }).catch(() => sec.remove());
    return sec;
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

  const TOUR_ROWS = [
    { shot: "job", tag: "JOB DETAIL", title: "Know exactly what each job is missing",
      text: "Open any job to see what it asks for and what you already have. The radar shows the shape of the fit; the lists say what to do next.",
      ticks: ["Missing skills, most important first, each with a concrete next step",
        "Half credit for related skills and for ones you are still learning",
        "Your resume beside the posting, with the matches lit on both sides"],
      badges: [{ pos: "tr", k: "PARTIAL MATCH", b: "52", tone: "warn" }, { pos: "br", k: "HALF CREDIT", b: "REST APIs", tone: "warn" }] },
    { shot: "bullets", tag: "BULLET REWRITER", title: "Your own bullets, aimed at the job",
      text: "SkillScan rewords the bullets you already have so they lead with what the job asks for. It never adds tools, numbers or titles: the code checks every rewrite before you see it.",
      ticks: ["Accept, reject or copy each one", "Labelled reworded, already relevant, or kept as written",
        "Your choices stay while you move between jobs"],
      badges: [{ pos: "tr", k: "INVENTED", b: "nothing" }] },
    { shot: "roadmap", tag: "ROADMAP", title: "One plan for every gap",
      text: "The roadmap adds up the gaps across all your jobs, so you can see which skills open the most doors, weighted by how much each job needs them.",
      ticks: ["\"Needed by 3 of 8 jobs\", with a bar for the share", "A filter by importance: high, medium, low",
        "The skills you already have, and how many jobs each one counts for"],
      badges: [{ pos: "bl", k: "DOCKER", b: "3 of 8 jobs" }] },
  ];

  /** See it in action: a wide picture of the results, then rows alternating text and picture. */
  function tour() {
    const copy = (r) => el("div", { class: "tour-copy" }, [
      label(r.tag), el("h3", { text: r.title }), el("p", { text: r.text }),
      el("ul", { class: "ticks" }, r.ticks.map((t) => el("li", { text: t }))),
    ]);
    const wide = {
      tag: "RESULTS", title: "Every job, ranked by the skills it asks for",
      text: "One score per job, from 0 to 100: the share of its skills your resume covers, weighted by importance. The summary picks out your best match and the gaps that come up most.",
      ticks: ["Best match, average score, and how many jobs are strong, partial or weak",
        "The top gaps across every job, with how many ask for each",
        "A card per job, with its missing skills by importance"],
    };
    return el("section", { class: "section", "aria-labelledby": "tour-title" }, [
      sectionHead(3, "TOUR", "See it in action", "Pictures of the real pages, from the sample data.", "tour-title"),
      el("div", { class: "tour" }, [
        el("div", { class: "tour-wide" }, [copy(wide), shot("results", {
          badges: [{ pos: "tr", k: "BEST MATCH", b: "93" }, { pos: "bc", k: "TOP GAP", b: "Docker · 3 of 8", tone: "warn" }],
        })]),
        ...TOUR_ROWS.map((r, i) => el("div", { class: `tour-row ${i % 2 ? "flip" : ""}` }, [
          copy(r), shot(r.shot, { badges: r.badges }),
        ])),
      ]),
    ]);
  }

  function whoFor() {
    const cards = [
      { ico: "cap", title: "Students and new grads",
        text: "See which skills internships and junior roles ask for, which of yours already count, and what to learn first." },
      { ico: "switch", title: "Career switchers",
        text: "Related skills count half, so you see what carries over from your current work (MySQL toward PostgreSQL) and what is new." },
      { ico: "target", title: "Aiming at one job",
        text: "Paste its description with your resume: it is scored first, with its own gaps, radar and reworded bullets." },
    ];
    return el("section", { class: "section", "aria-labelledby": "who-title" }, [
      sectionHead(4, "WHO IT'S FOR", "Made for the job hunt", null, "who-title"),
      el("ul", { class: "who-cards" }, cards.map((c) => el("li", { class: "who-card panel" }, [
        el("span", { class: "ico-box" }, [icon(c.ico)]), el("h3", { text: c.title }), el("p", { text: c.text }),
      ]))),
    ]);
  }

  function faq() {
    const provider = el("span", { text: "" });
    getStatus().then((s) => {
      provider.textContent = s.provider === "mock"
        ? " This server runs the mock provider: sample answers, no AI."
        : ` This server uses ${s.provider === "claude" ? "Claude" : s.provider === "gemini" ? "Gemini" : s.provider}.`;
    }).catch(() => {});
    const items = [
      ["Is my resume stored anywhere?", ["No. The server reads it in memory for one analysis and drops it: it is never written to disk, logged, or put in an error message. In your browser the result lives only in this tab's memory, and a reload forgets it."]],
      ["Which files can I upload?", ["PDF, DOCX or plain text, up to 5 MB. A scanned PDF is a picture of text, with no text to read: export a PDF from your editor, or upload the DOCX."]],
      ["How is the match score calculated?", ["Each job lists the skills it asks for, weighted by importance: high 3, medium 2, low 1. The score is the share of that weight your resume covers. A related skill, or one you say you are still learning, counts half.",
        el("a", { href: "#/about", text: "How scoring works →" })]],
      ["Will the AI invent experience for me?", ["No. Suggested bullets only rephrase what your resume already says. The code checks every rewrite for new numbers, new skills and new words, and drops any that fail."]],
      ["Which AI does it use?", [el("span", {}, ["The one the server is set up with: Gemini or Claude, through its API. It reads your skills and rewords your bullets; the ranking comes from embeddings and skill weights.", provider])]],
      ["Why does it score only 10 jobs?", ["Embeddings pick the 10 postings closest to your resume, so the analysis goes to the jobs most likely to fit. To score a job outside them, paste its description on the Scan page."]],
      ["How long does a scan take?", ["About 20 to 30 seconds with a real AI provider, and the log shows each step as it happens. The sample data loads at once."]],
      ["Do I need an account?", ["No. There is no sign-up and nothing to log in to."]],
    ];
    return el("section", { class: "section", "aria-labelledby": "faq-title" }, [
      el("div", { class: "faq-layout" }, [
        el("div", { class: "faq-intro" }, [
          sectionHead(6, "FAQ", "Questions, answered", "Short answers about privacy, scoring and the AI. The About page has the details.", "faq-title"),
          el("a", { class: "btn ghost", href: "#/about", text: "How SkillScan works" }),
        ]),
        el("div", { class: "faq-list" }, items.map(([q, parts]) => el("details", { class: "faq-item" }, [
          el("summary", { text: q }),
          el("div", { class: "answer" }, parts.map((p) => (typeof p === "string" ? el("p", { text: p }) : el("p", {}, [p])))),
        ]))),
      ]),
    ]);
  }

  function cta() {
    return el("section", { class: "cta panel hud", "aria-labelledby": "cta-title" }, [
      el("div", { class: "cta-scope", "aria-hidden": "true" }),
      label("READY"),
      el("h2", { id: "cta-title" }, ["Find the gap. ", el("span", { class: "accent", text: "Close it." })]),
      el("p", { text: "Upload your resume and see your ranked jobs, your gaps and your reworded bullets in about half a minute. Or look around with the sample data first." }),
      el("div", { class: "actions-row" }, [
        el("a", { class: "btn primary", href: "#/scan", text: "Start scan", onclick: (e) => { e.preventDefault(); newScan(); } }),
        el("button", { class: "btn ghost", type: "button", text: "Try sample data", onclick: (e) => useSample(e.currentTarget) }),
      ]),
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
        sectionHead(5, "PRIVACY", "Processed in memory, never stored.", null, "privacy-title"),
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
      return el("div", { class: "home" }, [hero(), statsBand(), ticker(), howItWorks(), features(), tour(), whoFor(), privacy(), faq(), cta()]);
    },
  };

  window.SS = Object.assign(window.SS || {}, { homePage: page });
})();
