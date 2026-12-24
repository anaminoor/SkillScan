/* Home: the radar hero, the Try it strip, how it works, features, stats and the privacy promise.
   The hero's effects are in hero.js and the strip in tryit.js (DESIGN.md, Motion, Home). */
(function () {
  const { el, svg, tag, shell, router, loadJobs, heroFx, tryIt } = window.SS;

  const REDUCE = window.matchMedia("(prefers-reduced-motion: reduce)");
  const FINE = window.matchMedia("(hover: hover) and (pointer: fine)");
  const MAX_TILT = 3; // degrees, for the feature cards
  // The Bullet rewriter card's example: fictional, and the rewrite only rephrases it (no new skill,
  // tool or number). test_frontend runs it through rewriter.check_rewrite.
  const BEFORE = "Made charts of weekly sales totals in Pandas and wrote a script that cleaned the data first.";
  const AFTER = "Wrote a script that cleaned the sales data, then charted weekly totals in Pandas.";
  // Measured on the live site, as the README says: "takes 2–8 seconds on the live site".
  const SCAN_TIME = "2–8s";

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
      const g = svg("g", { class: `blip ${kind}`, "data-deg": String(deg), "data-name": name });
      // Lit as the sweep passes: its cycle starts when the leading edge reaches this angle.
      g.style.animationDelay = `${((deg / 360) * SWEEP_S - SWEEP_S).toFixed(2)}s`;
      g.append(svg("circle", { cx: x.toFixed(1), cy: y.toFixed(1), r: kind === "hit" ? 5 : 4.5 }));
      const label = svg("text", { x: (x + 9).toFixed(1), y: (y + 4).toFixed(1) });
      label.textContent = name;
      g.append(label);
      blips.append(g);
    }
    s.append(svg("g", { class: "pings" }), blips, svg("circle", { cx: C, cy: C, r: 4, class: "core" }));
    const found = BLIPS.filter((b) => b[3] === "hit").map((b) => b[2][0] + b[2].slice(1).toLowerCase());
    const gaps = BLIPS.filter((b) => b[3] === "gap").map((b) => b[2][0] + b[2].slice(1).toLowerCase());
    // One tab stop: arrow keys pick a blip, Enter pings (hero.js). The label says what it shows.
    return el("div", {
      class: "hero-visual", tabindex: "0", role: "group", "aria-roledescription": "radar",
      "aria-label": `Sample skill radar. Found: ${found.join(", ")}. Missing: ${gaps.join(", ")}. ` +
        "Arrow keys pick a skill, Enter sends a ping.",
    }, [s, el("p", { class: "sr-only radar-status", role: "status", "aria-live": "polite" })]);
  }

  /** "Start scan", with the corner brackets that lock on to it (hero.js pulls it toward the pointer). */
  function startScan() {
    return el("span", { class: "lock" }, [
      ...["tl", "tr", "bl", "br"].map((c) => el("span", { class: `lk ${c}`, "aria-hidden": "true" })),
      el("a", { class: "btn", href: "#/scan", text: "Start scan" }),
    ]);
  }

  function group(cls, children) {
    const g = svg("g", { class: cls });
    g.append(...children);
    return g;
  }

  /** Each step's small preview (96x48), played once on hover, focus or tap (home.css). */
  const PREVIEWS = {
    1: () => [ // a file drops into the tray
      svg("path", { d: "M22 32V40H74V32", class: "tray" }),
      group("file", [
        svg("path", { d: "M40 6H52L58 12V34H40Z" }), svg("path", { d: "M52 6V12H58", class: "dim" }),
        svg("path", { d: "M44 19H54M44 24H54M44 29H50", class: "dim" }),
      ]),
    ],
    2: () => [ // the radar finds three blips
      svg("circle", { cx: 48, cy: 24, r: 20, class: "dim" }), svg("circle", { cx: 48, cy: 24, r: 10, class: "dim" }),
      svg("path", { d: "M48 24L48 4A20 20 0 0 1 65.3 14Z", class: "msweep" }),
      svg("circle", { cx: 58, cy: 14, r: 2.5, class: "mb b1" }), svg("circle", { cx: 37, cy: 31, r: 2.5, class: "mb b2" }),
      svg("circle", { cx: 54, cy: 36, r: 2.5, class: "mb b3 gap" }),
    ],
    3: () => [ // the gap in a bar closes
      svg("rect", { x: 10, y: 20, width: 36, height: 8, rx: 2, class: "seg left" }),
      svg("rect", { x: 54, y: 20, width: 32, height: 8, rx: 2, class: "seg right" }),
      svg("path", { d: "M50 14V34", class: "gapmark" }),
    ],
  };

  function step(n, title, text) {
    const art = svg("svg", { class: `preview p${n}`, viewBox: "0 0 96 48", "aria-hidden": "true", focusable: "false" });
    art.append(...PREVIEWS[n]());
    const li = el("li", { class: "how-step panel", tabindex: "0" }, [
      el("div", { class: "step-top" }, [el("div", { class: "step-n", text: `0${n}` }), art]),
      el("h3", { text: title }),
      el("p", { text }),
    ]);
    const play = () => { li.classList.remove("play"); void li.offsetWidth; li.classList.add("play"); };
    li.addEventListener("pointerenter", (e) => { if (e.pointerType !== "touch") play(); });
    li.addEventListener("pointerleave", (e) => { if (e.pointerType !== "touch") li.classList.remove("play"); });
    li.addEventListener("focus", play);
    li.addEventListener("blur", () => li.classList.remove("play"));
    li.addEventListener("pointerdown", (e) => { if (e.pointerType === "touch") play(); }); // a tap plays it too
    return li;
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

  function feature(name, title, text, extra) {
    const icon = svg("svg", { class: "feature-icon", viewBox: "0 0 32 32", "aria-hidden": "true", focusable: "false" });
    icon.append(...ICONS[name]());
    const card = el("div", { class: "feature panel", tabindex: "0" }, [
      ...["tl", "tr", "bl", "br"].map((c) => el("span", { class: `corner ${c}`, "aria-hidden": "true" })),
      el("div", { class: "feature-head" }, [tag(name), icon]),
      el("h3", { text: title }), el("p", { text }), ...(extra ? [extra] : []),
    ]);
    featureFx(card);
    return card;
  }

  /** A slight tilt toward the pointer and a glow along the border where it is (mouse and pen);
      a tap lights the border where it landed; keyboard focus lights it too. .fx-on plays the icon. */
  function featureFx(card) {
    let frame = 0, timer = 0;
    const glowAt = (e) => {
      const box = card.getBoundingClientRect();
      const x = (e.clientX - box.left) / box.width, y = (e.clientY - box.top) / box.height;
      card.style.setProperty("--mx", `${(x * 100).toFixed(1)}%`);
      card.style.setProperty("--my", `${(y * 100).toFixed(1)}%`);
      return { x, y };
    };
    card.addEventListener("pointerenter", (e) => { if (e.pointerType !== "touch") card.classList.add("fx-on"); });
    card.addEventListener("pointermove", (e) => {
      if (e.pointerType === "touch" || !FINE.matches) return;
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const { x, y } = glowAt(e);
        const still = REDUCE.matches || card.classList.contains("dragging") || e.target.closest(".ba");
        card.style.setProperty("--rx", still ? "0deg" : `${((0.5 - y) * 2 * MAX_TILT).toFixed(2)}deg`);
        card.style.setProperty("--ry", still ? "0deg" : `${((x - 0.5) * 2 * MAX_TILT).toFixed(2)}deg`);
        card.classList.add("tilting");
      });
    });
    card.addEventListener("pointerleave", () => {
      cancelAnimationFrame(frame);
      card.classList.remove("tilting", "fx-on");
      card.style.removeProperty("--rx");
      card.style.removeProperty("--ry");
    });
    card.addEventListener("pointerdown", (e) => {
      if (e.pointerType !== "touch") return;
      glowAt(e);
      document.querySelectorAll(".feature.touched").forEach((c) => { if (c !== card) c.classList.remove("touched", "fx-on"); });
      card.classList.add("touched", "fx-on");
      clearTimeout(timer);
      timer = setTimeout(() => card.classList.remove("touched", "fx-on"), 1600);
    });
    card.addEventListener("focus", () => card.classList.add("fx-on"));
    card.addEventListener("blur", () => { if (!card.matches(":hover")) card.classList.remove("fx-on"); });
  }

  /** A sentence as word spans (with the spaces between them), so the slider can swap whole words. */
  function words(text) {
    const out = [];
    text.split(" ").forEach((w, i) => { if (i) out.push(" "); out.push(el("span", { class: "w", text: w })); });
    return out;
  }

  /** The Bullet rewriter card's before/after slider: a native range input over two stacked
      sentences. Words swap whole: a "before" word shows only if it ends left of the handle, an
      "after" word only if it starts right of it, so no word is ever cut and none overlap. Hidden
      words keep their place (opacity), and screen readers read both sentences whole. */
  function beforeAfter() {
    const GAP = 14; // px kept clear on each side of the handle: its knob is 24px wide
    const box = el("div", { class: "ba", style: "--v:50" }, [
      el("span", { class: "ba-tint", "aria-hidden": "true" }),
      el("div", { class: "ba-text ba-before" }, [el("span", { class: "ba-tag w", text: "BEFORE" }),
        el("p", {}, [el("span", { class: "sr-only", text: "Before: " }), ...words(BEFORE)])]),
      el("div", { class: "ba-text ba-after" }, [el("span", { class: "ba-tag w", text: "AFTER" }),
        el("p", {}, [el("span", { class: "sr-only", text: "After: " }), ...words(AFTER)])]),
      el("span", { class: "ba-handle", "aria-hidden": "true" }),
    ]);
    const before = [...box.querySelectorAll(".ba-before .w")], after = [...box.querySelectorAll(".ba-after .w")];
    let spans = []; // [span, left, right, isBefore], measured in the box's own pixels
    const measure = () => {
      const b = box.getBoundingClientRect();
      spans = [...before.map((s) => [s, true]), ...after.map((s) => [s, false])].map(([s, isBefore]) => {
        const r = s.getBoundingClientRect();
        return [s, r.left - b.left, r.right - b.left, isBefore];
      });
      swap();
    };
    const swap = () => {
      const x = (Number(range.value) / 100) * box.clientWidth;
      for (const [s, left, right, isBefore] of spans) {
        s.classList.toggle("off", isBefore ? right > x - GAP : left < x + GAP);
      }
    };
    const range = el("input", {
      type: "range", class: "ba-range", min: "0", max: "100", step: "1", value: "50",
      "aria-label": "Compare the bullet before and after rewording",
      "aria-valuetext": "Divider in the middle: before on the left, after on the right",
    });
    const card = () => box.closest(".feature");
    range.addEventListener("input", () => {
      const v = Number(range.value);
      box.style.setProperty("--v", String(v));
      swap();
      range.setAttribute("aria-valuetext", v <= 5 ? "Showing the rewrite" : v >= 95 ? "Showing the original" :
        `Divider at ${v}%: before on the left, after on the right`);
    });
    range.addEventListener("pointerdown", () => { const c = card(); if (c) c.classList.add("dragging"); });
    const done = () => { const c = card(); if (c) c.classList.remove("dragging"); };
    range.addEventListener("pointerup", done);
    range.addEventListener("pointercancel", done);
    box.append(range);
    // Word positions change with the card's width and once the web fonts arrive.
    new ResizeObserver(measure).observe(box);
    if (document.fonts) document.fonts.ready.then(measure);
    return box;
  }

  /** The stats row: two counts read from GET /api/jobs, and the scan time the README states. */
  function stats() {
    const item = (id, label, help) => {
      const value = el("span", { class: "stat-value", text: "…" });
      const tip = el("span", { class: "stat-tip", id: `stat-${id}`, role: "note", text: help });
      const button = el("button", { type: "button", class: "stat", "aria-expanded": "false", "aria-describedby": tip.id }, [
        value, el("span", { class: "stat-label", text: label }),
      ]);
      const li = el("li", { class: "stat-item" }, [button, tip]);
      button.addEventListener("click", () => {
        const open = !li.classList.contains("open");
        li.parentElement.querySelectorAll(".stat-item.open").forEach((o) => {
          o.classList.remove("open"); o.querySelector(".stat").setAttribute("aria-expanded", "false");
        });
        li.classList.toggle("open", open);
        button.setAttribute("aria-expanded", String(open));
      });
      button.addEventListener("keydown", (e) => {
        if (e.key === "Escape" && li.classList.contains("open")) { li.classList.remove("open"); button.setAttribute("aria-expanded", "false"); }
      });
      return { li, value };
    };
    const jobs = item("jobs", "Jobs indexed",
      "Job postings in the search index, counted live from the server. A scan ranks your resume against them.");
    const skills = item("skills", "Skills these jobs ask for",
      "Different skills those jobs ask for, counted live. SkillScan spots each one in a resume, aliases included (Postgres, JS).");
    const time = item("time", "Scan time",
      "Measured on the live site (Render's free plan): about 2 s for a short resume, 7 s for a two-page one. " +
      "A scan makes no AI call; tailoring bullets is a separate step. The first visit after a quiet spell adds about a minute while the server wakes.");
    time.value.textContent = SCAN_TIME;
    loadJobs().then((data) => {
      jobs.value.textContent = String(data.count);
      skills.value.textContent = String(new Set(data.jobs.flatMap((j) => j.required_skills.map((r) => r.skill.toLowerCase()))).size);
    }).catch(() => {
      jobs.value.textContent = "–"; skills.value.textContent = "–";
    });
    return el("section", { class: "block stats-block", "aria-labelledby": "stats-title" }, [
      tag("BY THE NUMBERS"),
      el("h2", { id: "stats-title", class: "sr-only", text: "SkillScan by the numbers" }),
      el("ul", { class: "stats" }, [jobs.li, skills.li, time.li]),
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
    const start = startScan();
    const sample = shell.sampleButton("Try sample data", "solid");

    const page = el("section", { class: "page home" }, [
      el("div", { class: "hero" }, [
        el("div", { class: "hero-bg", "aria-hidden": "true" }, [el("div", { class: "hero-spot" })]),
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

      tryIt(),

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
          feature("BULLETS", "Bullet rewriter", "Your own bullets reworded toward the job. Copy, accept or reject each one.", beforeAfter()),
          feature("ROADMAP", "Learning roadmap", "Missing skills across all your matches, ranked by how many jobs need them."),
          feature("HONEST", "Never invents", "Suggestions only rephrase what your resume says. New skills or numbers are rejected."),
        ]),
      ]),

      stats(),

      el("section", { class: "block privacy panel", "aria-labelledby": "priv-title", "data-reveal": "" }, [
        tag("PRIVACY"),
        el("h2", { id: "priv-title", text: "Your resume is read in memory, then forgotten" }),
        el("ul", { class: "checks" }, [
          el("li", { text: "Never written to disk or logged on the server." }),
          el("li", { text: "Results stay in this tab only: not in browser storage, gone on reload." }),
          el("li", { text: "No signup, no login, no analytics." }),
          el("li", { text: "The PDF report you download is made in your browser." }),
          shell.providerNote("li"),
        ]),
        el("a", { class: "more", href: "#/about", text: "How scoring and privacy work →" }),
      ]),
    ]);
    root.append(page);

    // Close an open stat explanation on a click or tap anywhere else.
    const closeStats = (e) => {
      if (e.target.closest && e.target.closest(".stat-item")) return;
      page.querySelectorAll(".stat-item.open").forEach((o) => {
        o.classList.remove("open"); o.querySelector(".stat").setAttribute("aria-expanded", "false");
      });
    };
    document.addEventListener("click", closeStats);
    let stopHero = null;
    try { stopHero = heroFx(page); } catch (e) { stopHero = null; } // the CSS radar still turns
    return () => {
      document.removeEventListener("click", closeStats);
      if (stopHero) stopHero();
    };
  }

  router.add("/", { title: "", render });
})();
