/* Home: the radar hero, how it works, features and the privacy promise. */
(function () {
  const { el, svg, tag, shell, router } = window.SS;

  const SWEEP_S = 4; // one turn of the sweep, in seconds (as .hero-radar .sweep in pages.css)
  // Blips: angle clockwise from the top (degrees), distance from the centre (0-1), skill, found or gap.
  const BLIPS = [
    [28, 0.62, "PYTHON", "hit"], [74, 0.38, "SQL", "hit"], [118, 0.78, "DOCKER", "gap"],
    [163, 0.52, "PYTORCH", "hit"], [212, 0.84, "KUBERNETES", "gap"], [246, 0.3, "GIT", "hit"],
    [292, 0.66, "AWS", "gap"], [332, 0.46, "PANDAS", "hit"],
  ];

  function radar() {
    const R = 180, C = 200;
    const s = svg("svg", { viewBox: "0 0 400 400", class: "hero-radar", "aria-hidden": "true", focusable: "false" });
    const grid = svg("g", { class: "grid" });
    [1, 0.75, 0.5, 0.25].forEach((f) => grid.append(svg("circle", { cx: C, cy: C, r: R * f })));
    grid.append(svg("path", { d: `M${C} ${C - R}V${C + R}M${C - R} ${C}H${C + R}` }));
    for (let a = 0; a < 360; a += 30) {
      const rad = (a * Math.PI) / 180;
      const x1 = C + Math.sin(rad) * (R - 8), y1 = C - Math.cos(rad) * (R - 8);
      const x2 = C + Math.sin(rad) * R, y2 = C - Math.cos(rad) * R;
      grid.append(svg("line", { x1, y1, x2, y2, class: "tick" }));
    }
    s.append(grid);

    // The sweep: a fan of thin wedges fading out behind the leading edge at the top.
    const sweep = svg("g", { class: "sweep" });
    const STEPS = 12, SPAN = 54;
    for (let i = 0; i < STEPS; i++) {
      const a0 = (-(i + 1) * SPAN) / STEPS, a1 = (-i * SPAN) / STEPS;
      const p = (deg) => [C + Math.sin((deg * Math.PI) / 180) * R, C - Math.cos((deg * Math.PI) / 180) * R];
      const [x0, y0] = p(a0), [x1, y1] = p(a1);
      sweep.append(svg("path", {
        d: `M${C} ${C}L${x0.toFixed(1)} ${y0.toFixed(1)}A${R} ${R} 0 0 1 ${x1.toFixed(1)} ${y1.toFixed(1)}Z`,
        "fill-opacity": (0.34 * (1 - i / STEPS)).toFixed(3),
      }));
    }
    sweep.append(svg("line", { x1: C, y1: C, x2: C, y2: C - R, class: "edge" }));
    s.append(sweep);

    const blips = svg("g", { class: "blips" });
    for (const [deg, dist, name, kind] of BLIPS) {
      const rad = (deg * Math.PI) / 180;
      const x = C + Math.sin(rad) * R * dist, y = C - Math.cos(rad) * R * dist;
      const g = svg("g", { class: `blip ${kind}` });
      // Lit as the sweep passes: its cycle starts when the leading edge reaches this angle.
      g.style.animationDelay = `${((deg / 360) * SWEEP_S - SWEEP_S).toFixed(2)}s`;
      g.append(svg("circle", { cx: x.toFixed(1), cy: y.toFixed(1), r: kind === "hit" ? 5 : 4.5 }));
      const label = svg("text", { x: (x + 9).toFixed(1), y: (y + 4).toFixed(1) });
      label.textContent = name;
      g.append(label);
      blips.append(g);
    }
    s.append(blips, svg("circle", { cx: C, cy: C, r: 4, class: "core" }));
    return el("div", { class: "hero-visual" }, [s]);
  }

  function step(n, title, text) {
    return el("li", { class: "how-step panel" }, [
      el("div", { class: "step-n", text: `0${n}` }),
      el("h3", { text: title }),
      el("p", { text }),
    ]);
  }

  /** Each feature's icon, drawn on a 32x32 grid; its parts act out the feature on hover (motion.css). */
  const ICONS = {
    RANKED: () => [
      svg("circle", { cx: 16, cy: 16, r: 11, class: "dim" }),
      svg("circle", { cx: 16, cy: 16, r: 11, class: "ring-fill" }),
    ],
    RADAR: () => [
      svg("circle", { cx: 16, cy: 16, r: 12, class: "dim" }), svg("circle", { cx: 16, cy: 16, r: 6, class: "dim" }),
      svg("path", { d: "M16 4V28M4 16H28", class: "dim" }),
      svg("path", { d: "M16 16L16 4A12 12 0 0 1 26.4 10Z", class: "sweep" }),
    ],
    DIFF: () => [
      svg("path", { d: "M4 8H13", class: "diff-l hit" }), svg("path", { d: "M4 16H11", class: "diff-l" }),
      svg("path", { d: "M4 24H13", class: "diff-l hit" }),
      svg("path", { d: "M19 8H28", class: "diff-l hit" }), svg("path", { d: "M19 16H26", class: "diff-l miss" }),
      svg("path", { d: "M19 24H28", class: "diff-l hit" }),
    ],
    BULLETS: () => [
      svg("circle", { cx: 5, cy: 11, r: 1.5 }), svg("path", { d: "M10 11H27", class: "old" }),
      svg("path", { d: "M10 11H24", class: "new" }),
      svg("circle", { cx: 5, cy: 21, r: 1.5, class: "dim" }), svg("path", { d: "M10 21H22", class: "dim" }),
    ],
    ROADMAP: () => [
      svg("path", { d: "M8 27V9", class: "bar-i" }), svg("path", { d: "M16 27V14", class: "bar-i" }),
      svg("path", { d: "M24 27V19", class: "bar-i" }), svg("path", { d: "M4 27.5H28", class: "dim" }),
    ],
    HONEST: () => [
      svg("rect", { x: 5, y: 5, width: 22, height: 22, rx: 3, class: "dim" }),
      svg("path", { d: "M10 16.5L14.5 21L22.5 11", class: "dim" }),
      svg("path", { d: "M10 16.5L14.5 21L22.5 11", class: "check" }),
    ],
  };

  function feature(name, title, text) {
    const icon = svg("svg", { class: "feature-icon", viewBox: "0 0 32 32", "aria-hidden": "true", focusable: "false" });
    icon.append(...ICONS[name]());
    return el("div", { class: "feature panel" }, [
      ...["tl", "tr", "bl", "br"].map((c) => el("span", { class: `corner ${c}`, "aria-hidden": "true" })),
      el("div", { class: "feature-head" }, [tag(name), icon]),
      el("h3", { text: title }), el("p", { text }),
    ]);
  }

  /** The three steps, joined by a rail that motion.js draws as the page scrolls. */
  function steps(items) {
    const rail = el("div", { class: "steps-rail", "aria-hidden": "true" }, [
      el("span", { class: "track" }), el("span", { class: "fill" }),
      ...items.map(() => el("span", { class: "node" })),
    ]);
    return el("div", { class: "steps-wrap" }, [rail, el("ol", { class: "steps" }, items)]);
  }

  function render(root) {
    const start = el("a", { class: "btn", href: "#/scan", text: "Start scan" });
    const sample = shell.sampleButton("Try sample data", "solid");

    root.append(el("section", { class: "page home" }, [
      el("div", { class: "hero" }, [
        el("div", { class: "hero-bg", "aria-hidden": "true" }, [el("div", { class: "hero-grid" })]),
        el("div", { class: "hero-copy" }, [
          tag("SKILLSCAN", "resume vs real jobs"),
          el("h1", { class: "tagline" }, ["Find the gap. ", el("span", { text: "Close it." })]),
          el("p", { class: "lede", text: "Upload your resume to rank it against real job postings, see the skills " +
            "each one is missing, and get your own bullets reworded for the job. Nothing is made up." }),
          el("div", { class: "buttons" }, [sample, start]),
          el("p", { class: "hint", text: "The sample needs no upload and no API key." }),
          el("p", { class: "sample-error hidden", role: "alert" }),
        ]),
        radar(),
      ]),

      el("section", { class: "block", "aria-labelledby": "how-title" }, [
        tag("HOW IT WORKS"),
        el("h2", { id: "how-title", text: "Three steps, about a minute", "data-reveal": "" }),
        steps([
          step(1, "Upload", "Drop a PDF, DOCX or .txt resume. Paste a job description too if you have one in mind."),
          step(2, "Match", "SkillScan finds the closest jobs and scores each one by the skills it asks for and you have."),
          step(3, "Close the gap", "See what is missing, what to learn first, and your own bullets reworded for each job."),
        ]),
      ]),

      el("section", { class: "block", "aria-labelledby": "feat-title" }, [
        tag("FEATURES"),
        el("h2", { id: "feat-title", text: "Everything a scan gives you", "data-reveal": "" }),
        el("div", { class: "features", "data-reveal-group": "" }, [
          feature("RANKED", "Ranked matches", "Each job scored 0 to 100 by the weighted share of its required skills you cover."),
          feature("RADAR", "Skill radar", "Your skills against the job's on one chart: have, half credit, missing."),
          feature("DIFF", "Resume vs job", "Both texts side by side, matched phrases lit and missing requirements underlined."),
          feature("BULLETS", "Bullet rewriter", "Your own bullets reworded toward the job. Copy, accept or reject each one."),
          feature("ROADMAP", "Learning roadmap", "Missing skills across all your matches, ranked by how many jobs need them."),
          feature("HONEST", "Never invents", "Suggestions only rephrase what your resume says. New skills or numbers are rejected."),
        ]),
      ]),

      el("section", { class: "block privacy panel", "aria-labelledby": "priv-title", "data-reveal": "" }, [
        tag("PRIVACY"),
        el("h2", { id: "priv-title", text: "Your resume is read in memory, then forgotten" }),
        el("ul", { class: "checks" }, [
          el("li", { text: "Never written to disk or logged on the server." }),
          el("li", { text: "Results stay in this tab only: not in browser storage, gone on reload." }),
          el("li", { text: "No signup, no login, no analytics." }),
          el("li", { text: "The report you download is made in your browser." }),
          shell.providerNote("li"),
        ]),
        el("a", { class: "more", href: "#/about", text: "How scoring and privacy work →" }),
      ]),
    ]));
  }

  router.add("/", { title: "", render });
})();
