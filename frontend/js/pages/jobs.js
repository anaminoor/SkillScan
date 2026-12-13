/* Jobs (#/jobs): every indexed job from GET /api/jobs, with search and role and skill filters.
   With a result in memory, the jobs it ranked show their score and link to their detail page. */
(function () {
  const { el, ring, store, label, getJobs, jobHref, byImportance, motion } = window.SS;

  // Role families, read off the title. First match wins, so the order matters.
  const ROLES = [
    ["Mobile", /\b(ios|android|flutter|react native|mobile)\b/i],
    ["Full-stack", /full[- ]stack/i],
    ["AI / ML", /\b(ml|mlops|machine learning|nlp|llm|computer vision|ai)\b/i],
    ["Security & network", /\b(security|network)\b/i],
    ["QA & testing", /\b(qa|test)\b/i],
    ["Data", /\b(data|analytics|analyst|business intelligence|database|quantitative)\b/i],
    ["DevOps & cloud", /\b(devops|site reliability|cloud|platform)\b/i],
    ["Frontend", /\b(frontend|front-end|react|angular|vue|ui)\b/i],
    ["Embedded & systems", /embedded|c\+\+|robotics/i],
    ["Backend", /\b(backend|back-end|django|java|go|node|rails|php|api)\b|\.net\b/i],
  ];
  const OTHER = "Other";
  function roleOf(title) {
    const hit = ROLES.find(([, re]) => re.test(title));
    return hit ? hit[0] : OTHER;
  }

  // Filters stay while you move between pages; a reload forgets them.
  const state = { q: "", role: "", skill: "", sort: "" };

  function skeleton() {
    return el("div", { class: "jobs-grid", "aria-hidden": "true" }, Array.from({ length: 6 }, () =>
      el("div", { class: "job-tile panel" }, [
        el("span", { class: "skeleton line", style: "width:62%;height:1.1em" }),
        el("span", { class: "skeleton line", style: "width:40%" }),
        el("div", { class: "skills" }, [64, 48, 80, 56].map((w) => el("span", { class: "skeleton", style: `width:${w}px;height:22px` }))),
      ])));
  }

  function option(value, text, selected) {
    return el("option", { value, selected: selected ? true : null, text });
  }

  function build(root, jobs) {
    const matches = new Map((store.result ? store.result.matches : []).map((m) => [m.job_id, m]));
    const scanned = matches.size > 0;
    if (!state.sort) state.sort = scanned ? "score" : "title";
    for (const j of jobs) j.role = roleOf(j.title);

    const skillCount = new Map();
    for (const j of jobs) for (const s of j.required_skills) skillCount.set(s.skill, (skillCount.get(s.skill) || 0) + 1);
    const skillsByUse = [...skillCount].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
    const roleCount = new Map();
    for (const j of jobs) roleCount.set(j.role, (roleCount.get(j.role) || 0) + 1);
    const roles = [...ROLES.map(([r]) => r), OTHER].filter((r) => roleCount.has(r));
    if (state.skill && !skillCount.has(state.skill)) state.skill = "";
    if (state.role && !roleCount.has(state.role)) state.role = "";

    const search = el("input", {
      id: "job-search", type: "search", class: "ctl", value: state.q, autocomplete: "off",
      placeholder: "Search title, company or skill", "aria-describedby": "search-key",
    });
    const roleSel = el("select", { id: "role-filter", class: "ctl" },
      [option("", `All roles (${jobs.length})`, !state.role), ...roles.map((r) => option(r, `${r} (${roleCount.get(r)})`, state.role === r))]);
    const skillSel = el("select", { id: "skill-filter", class: "ctl" },
      [option("", "Any skill", !state.skill), ...skillsByUse.map(([s, n]) => option(s, `${s} (${n})`, state.skill === s))]);
    const sortSel = el("select", { id: "sort", class: "ctl" }, [
      scanned ? option("score", "Your score", state.sort === "score") : null,
      option("title", "Title", state.sort === "title"),
      option("company", "Company", state.sort === "company"),
    ]);
    // Index insights: the most requested skills and the jobs per role family, as bars that filter.
    const TOP_SKILLS = 8;
    const bar = (cls, name, n, max, i, onclick) => el("li", {}, [el("button", {
      type: "button", class: `ibar ${cls}`, style: `--i:${i}`, onclick, "data-value": name,
      "aria-label": `${name}: ${n} ${n === 1 ? "job" : "jobs"}. Show only these.`,
    }, [
      el("span", { class: "name", text: name }),
      el("span", { class: "track", "aria-hidden": "true" }, [el("i", { style: `width:${((n / max) * 100).toFixed(1)}%` })]),
      el("span", { class: "n", "aria-hidden": "true", text: `${n} ${n === 1 ? "job" : "jobs"}` }),
    ])]);
    const topSkills = skillsByUse.slice(0, TOP_SKILLS);
    const rolesByCount = roles.map((r) => [r, roleCount.get(r)]).sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0]));
    const skillBars = topSkills.map(([s, n], i) => bar("skill", s, n, topSkills[0][1], i, () => {
      state.skill = state.skill === s ? "" : s; skillSel.value = state.skill; paint();
    }));
    const roleBars = rolesByCount.map(([r, n], i) => bar("role", r, n, rolesByCount[0][1], i, () => {
      state.role = state.role === r ? "" : r; roleSel.value = state.role; paint();
    }));
    const insights = el("section", { class: "insights", "aria-label": "Index insights" }, [
      el("div", { class: "insight panel" }, [
        label("MOST REQUESTED"), el("h2", { text: `The ${TOP_SKILLS} skills most jobs ask for` }),
        el("ul", { class: "ibars" }, skillBars),
      ]),
      el("div", { class: "insight panel" }, [
        label("ROLES"), el("h2", { text: "Jobs per role family" }),
        el("ul", { class: "ibars" }, roleBars),
      ]),
    ]);
    function syncBars() {
      for (const li of skillBars) { const b = li.firstChild; b.setAttribute("aria-pressed", String(b.dataset.value === state.skill)); }
      for (const li of roleBars) { const b = li.firstChild; b.setAttribute("aria-pressed", String(b.dataset.value === state.role)); }
    }

    const count = el("p", { class: "sub jobs-count", role: "status", "aria-live": "polite" });
    const clearBtn = el("button", { class: "mini", type: "button", text: "Clear filters" });
    const grid = el("ul", { class: "jobs-grid" });

    function tone(skill, m) {
      if (!m) return "";
      if (m.matched_skills.includes(skill)) return "ok";
      if (m.partial_skills.some((p) => p.skill === skill)) return "warn";
      return "miss";
    }

    function tile(j) {
      const m = matches.get(j.job_id);
      const skillsSorted = [...j.required_skills].sort(byImportance);
      return el("li", { class: `job-tile panel ${m ? "scanned" : ""}` }, [
        el("div", { class: "tile-top" }, [
          el("div", { class: "tile-head" }, [
            el("h2", { class: "tile-title", text: j.title }),
            el("div", { class: "co" }, [j.company, j.location ? el("span", { class: "loc", text: ` · ${j.location}` }) : null]),
          ]),
          m ? ring(m.score) : null,
        ]),
        el("div", { class: "tile-meta" }, [
          el("span", { class: "role-tag", text: j.role }),
          el("span", { class: "sub", text: `${j.required_skills.length} skills` }),
        ]),
        el("ul", { class: "skills tile-skills", "aria-label": "Required skills" }, skillsSorted.map((s) =>
          el("li", {}, [el("button", {
            type: "button", class: `chip skill-chip ${tone(s.skill, m)} ${state.skill === s.skill ? "picked" : ""}`,
            title: `${s.importance} importance${m ? ` · ${{ ok: "on your resume", warn: "half credit", miss: "missing" }[tone(s.skill, m)]}` : ""}. Show jobs that need ${s.skill}.`,
            onclick: () => { state.skill = state.skill === s.skill ? "" : s.skill; skillSel.value = state.skill; paint(); },
          }, [el("i", { class: `dot ${s.importance}`, "aria-hidden": "true" }), s.skill])]))),
        m ? el("a", { class: "tile-link", href: jobHref(m), text: "Open your analysis →" })
          : scanned ? el("span", { class: "tile-note", text: "Not among your scan's closest jobs" }) : null,
      ]);
    }

    function visible() {
      const q = state.q.trim().toLowerCase();
      const list = jobs.filter((j) =>
        (!state.role || j.role === state.role) &&
        (!state.skill || j.required_skills.some((s) => s.skill === state.skill)) &&
        (!q || [j.title, j.company, j.location || "", ...j.required_skills.map((s) => s.skill)].some((t) => t.toLowerCase().includes(q))));
      const score = (j) => (matches.has(j.job_id) ? matches.get(j.job_id).score : -1);
      const by = {
        score: (a, b) => score(b) - score(a) || a.title.localeCompare(b.title),
        title: (a, b) => a.title.localeCompare(b.title),
        company: (a, b) => a.company.localeCompare(b.company) || a.title.localeCompare(b.title),
      }[state.sort] || ((a, b) => a.title.localeCompare(b.title));
      return list.sort(by);
    }

    function paint() {
      syncBars();
      const list = visible();
      const filtered = state.q.trim() || state.role || state.skill;
      count.textContent = `Showing ${list.length} of ${jobs.length} jobs` +
        (state.skill ? ` that need ${state.skill}` : "") + (state.role ? ` in ${state.role}` : "");
      clearBtn.hidden = !filtered;
      grid.replaceChildren(...(list.length ? list.map(tile) : [el("li", { class: "empty jobs-empty" }, [
        "No job matches these filters. ",
        el("button", { class: "mini", type: "button", text: "Clear filters", onclick: clear }),
      ])]));
    }
    function clear() {
      state.q = ""; state.role = ""; state.skill = "";
      search.value = ""; roleSel.value = ""; skillSel.value = "";
      paint();
      search.focus();
    }

    search.addEventListener("input", () => { state.q = search.value; paint(); });
    search.addEventListener("keydown", (e) => { if (e.key === "Escape" && search.value) { e.stopPropagation(); search.value = ""; state.q = ""; paint(); } });
    roleSel.addEventListener("change", () => { state.role = roleSel.value; paint(); });
    skillSel.addEventListener("change", () => { state.skill = skillSel.value; paint(); });
    sortSel.addEventListener("change", () => { state.sort = sortSel.value; paint(); });
    clearBtn.addEventListener("click", clear);

    root.replaceChildren(
      insights,
      el("div", { class: "toolbar panel" }, [
        el("div", { class: "fld grow" }, [
          el("label", { for: "job-search", class: "label", text: "Search" }),
          el("div", { class: "search-wrap" }, [search, el("kbd", { class: "kbd", id: "search-key", title: "Press / to search", text: "/" })]),
        ]),
        el("div", { class: "fld" }, [el("label", { for: "role-filter", class: "label", text: "Role" }), roleSel]),
        el("div", { class: "fld" }, [el("label", { for: "skill-filter", class: "label", text: "Skill" }), skillSel]),
        el("div", { class: "fld" }, [el("label", { for: "sort", class: "label", text: "Sort by" }), sortSel]),
      ]),
      el("div", { class: "jobs-bar" }, [count, clearBtn]),
      scanned ? el("div", { class: "legend jobs-legend" }, [
        el("span", {}, [el("span", { class: "chip ok", text: "lit" }), " on your resume"]),
        el("span", {}, [el("span", { class: "chip warn", text: "amber" }), " half credit"]),
        el("span", {}, [el("span", { class: "chip miss", text: "red" }), " missing"]),
        el("span", {}, [el("i", { class: "dot high" }), " high ", el("i", { class: "dot medium" }), " medium ", el("i", { class: "dot low" }), " low importance"]),
      ]) : el("div", { class: "legend jobs-legend" }, [
        el("span", {}, [el("i", { class: "dot high" }), " high ", el("i", { class: "dot medium" }), " medium ", el("i", { class: "dot low" }), " low importance"]),
      ]),
      grid,
    );
    paint();
  }

  function load(root) {
    root.replaceChildren(skeleton());
    root.setAttribute("aria-busy", "true");
    getJobs().then((data) => {
      root.removeAttribute("aria-busy");
      if (!data.jobs.length) {
        root.replaceChildren(el("p", { class: "empty", text: "No jobs are indexed yet. Seed them with backend/scripts/seed_jobs.py." }));
        return;
      }
      build(root, data.jobs.map((j) => ({ ...j })));
      motion.reveal(root); // the first tiles appear in turn; filtering later redraws at once
    }).catch(() => {
      root.removeAttribute("aria-busy");
      root.replaceChildren(el("div", { class: "load-error panel" }, [
        label("OFFLINE"),
        el("p", { text: "Could not load the job index. The server may be starting or the index unavailable." }),
        el("button", { class: "btn ghost", type: "button", text: "Try again", onclick: () => load(root) }),
      ]));
    });
  }

  const page = {
    title: "Jobs",
    nav: "jobs",
    render() {
      const body = el("div", { class: "jobs-body" });
      const scanned = Boolean(store.result);
      const head = el("header", { class: "page-head" }, [
        label("JOB INDEX"),
        el("h1", { text: "Browse the indexed jobs" }),
        el("p", {
          class: "lede",
          text: "The postings SkillScan ranks your resume against, with the skills each one asks for. " +
            (scanned ? "Scores come from your last scan, which ranked its closest jobs." : "Run a scan to see your score on the closest ones."),
        }),
      ]);
      load(body);
      return el("section", { class: "jobs-page" }, [head, body]);
    },
  };

  window.SS = Object.assign(window.SS || {}, { jobsPage: page, roleOf });
})();
