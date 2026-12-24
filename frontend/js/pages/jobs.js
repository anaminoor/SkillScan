/* Jobs: every indexed job, with search, filters and sort. The list (GET /api/jobs) holds no resume
   data; with a result in memory, jobs that were analysed show their score and skills by colour. */
(function () {
  const { el, clear, tag, ring, route, store, router, loadJobs } = window.SS;

  let cache = null; // the job list, for this page load (job postings only)
  const filters = { q: "", location: "", skill: "", sort: "title" };

  function options(select, values, all) {
    clear(select).append(el("option", { value: "", text: all }), ...values.map(([v, label]) => el("option", { value: v, text: label })));
  }

  function skeleton() {
    return el("ul", { class: "jobs-list", "aria-busy": "true", "aria-label": "Loading jobs" },
      Array.from({ length: 6 }, () => el("li", { class: "jcard panel skeleton", "aria-hidden": "true" }, [
        el("span", { class: "sk sk-title" }), el("span", { class: "sk sk-line" }), el("span", { class: "sk sk-chips" }),
      ])));
  }

  /** Each analysed job's match, by job id, and the colour of each of its skills. */
  function analysed() {
    const state = store.get();
    const byId = new Map();
    if (!state) return byId;
    for (const m of state.data.matches) {
      const tone = new Map();
      m.matched_skills.forEach((s) => tone.set(s.toLowerCase(), "ok"));
      m.partial_skills.forEach((p) => tone.set(p.skill.toLowerCase(), "warn"));
      m.missing_skills.forEach((g) => tone.set(g.skill.toLowerCase(), "bad"));
      byId.set(m.job_id, { match: m, tone });
    }
    return byId;
  }

  function jobCard(job, hit) {
    const skills = [...job.required_skills].sort((a, b) =>
      ({ high: 0, medium: 1, low: 2 }[a.importance] - { high: 0, medium: 1, low: 2 }[b.importance]));
    return el("li", { class: `jcard panel ${hit ? "analysed" : ""}` }, [
      el("div", { class: "jcard-head" }, [
        el("div", {}, [
          el("h3", { class: "title", text: job.title }),
          el("div", { class: "co" }, [job.company, job.location ? el("span", { class: "dim", text: ` · ${job.location}` }) : null]),
        ]),
        hit ? ring(hit.match.score) : null,
      ]),
      el("ul", { class: "skills", "aria-label": "Required skills" }, skills.map((s) => {
        const tone = hit ? hit.tone.get(s.skill.toLowerCase()) || "dim" : "";
        return el("li", { class: `chip ${tone} w-${s.importance}`, title: `${s.importance} importance`, text: s.skill });
      })),
      hit ? el("a", { class: "more", href: route("job", job.job_id), text: "Open your analysis →" }) : null,
    ]);
  }

  function render(root) {
    const search = el("input", {
      type: "search", id: "job-q", placeholder: "Search title, company or skill", autocomplete: "off",
      "aria-keyshortcuts": "/",
    });
    const location = el("select", { id: "job-loc" });
    const skill = el("select", { id: "job-skill" });
    const sort = el("select", { id: "job-sort" });
    const count = el("p", { class: "count-line", role: "status" });
    const slot = el("div", { class: "jobs-slot" }, [skeleton()]);
    const reset = el("button", { class: "mini", type: "button", text: "Clear filters" });

    const field = (label, control, id) => el("div", { class: "filter-field" }, [el("label", { class: "label", for: id, text: label }), control]);
    root.append(el("section", { class: "page jobs" }, [
      el("div", { class: "page-head" }, [el("div", {}, [
        tag("JOBS", "the sample jobs SkillScan matches against"),
        el("h1", { text: "Browse the sample jobs" }),
        el("p", { class: "lede", text: "Sample job postings for fictional companies, written for this project, not live " +
          "listings. Each shows the skills it asks for. Press / to search." }),
      ])]),
      el("div", { class: "filters panel" }, [
        field("Search", search, "job-q"), field("Location", location, "job-loc"),
        field("Skill", skill, "job-skill"), field("Sort", sort, "job-sort"),
        el("div", { class: "filter-field reset" }, [reset]),
      ]),
      count,
      slot,
    ]));

    let jobs = [];
    let drawn = false; // the list rises into view on its first draw only, not on every filter change
    const hits = analysed();

    function draw() {
      const q = filters.q.trim().toLowerCase();
      const shown = jobs.filter((j) =>
        (!filters.location || j.location === filters.location) &&
        (!filters.skill || j.required_skills.some((s) => s.skill === filters.skill)) &&
        (!q || j.title.toLowerCase().includes(q) || j.company.toLowerCase().includes(q) ||
          j.required_skills.some((s) => s.skill.toLowerCase().includes(q))));
      const by = {
        title: (a, b) => a.title.localeCompare(b.title),
        company: (a, b) => a.company.localeCompare(b.company) || a.title.localeCompare(b.title),
        skills: (a, b) => b.required_skills.length - a.required_skills.length || a.title.localeCompare(b.title),
        score: (a, b) => ((hits.get(b.job_id) || { match: { score: -1 } }).match.score -
          (hits.get(a.job_id) || { match: { score: -1 } }).match.score) || a.title.localeCompare(b.title),
      }[filters.sort] || ((a, b) => a.title.localeCompare(b.title));
      shown.sort(by);
      const inScan = jobs.filter((j) => hits.has(j.job_id)).length;
      count.textContent = `Showing ${shown.length} of ${jobs.length} jobs` +
        (inScan ? ` · ${inScan} analysed in your scan` : "");
      clear(slot).append(shown.length
        ? el("ul", { class: "jobs-list", "data-reveal-group": drawn ? null : "" }, shown.map((j) => jobCard(j, hits.get(j.job_id))))
        : el("div", { class: "panel empty" }, ["No job matches these filters."]));
      drawn = true;
    }

    function fill() {
      const scored = jobs.some((j) => hits.has(j.job_id));
      const locations = [...new Set(jobs.map((j) => j.location).filter(Boolean))].sort();
      options(location, locations.map((l) => [l, l]), "All locations");
      const freq = new Map();
      jobs.forEach((j) => j.required_skills.forEach((s) => freq.set(s.skill, (freq.get(s.skill) || 0) + 1)));
      options(skill, [...freq].sort((a, b) => a[0].localeCompare(b[0])).map(([s, n]) => [s, `${s} (${n})`]), "All skills");
      clear(sort).append(
        el("option", { value: "title", text: "Title A-Z" }),
        el("option", { value: "company", text: "Company A-Z" }),
        el("option", { value: "skills", text: "Most skills" }),
        scored ? el("option", { value: "score", text: "Your score" }) : null,
      );
      if (filters.sort === "score" && !scored) filters.sort = "title";
      if (filters.location && !locations.includes(filters.location)) filters.location = "";
      if (filters.skill && !freq.has(filters.skill)) filters.skill = "";
      search.value = filters.q;
      location.value = filters.location;
      skill.value = filters.skill;
      sort.value = filters.sort;
    }

    async function load() {
      clear(slot).append(skeleton());
      count.textContent = "Loading jobs...";
      try {
        cache = cache || await loadJobs();
        jobs = cache.jobs;
        fill();
        draw();
      } catch (e) {
        count.textContent = "";
        const again = el("button", { class: "mini primary", type: "button", text: "Try again", onclick: load });
        clear(slot).append(el("div", { class: "panel log-error", role: "alert" }, [
          el("div", { class: "line err", text: `✗ ${e.message || "Could not load the jobs."}` }),
          el("div", { class: "line hint", text: "→ The job index may not be built yet. Try again in a moment." }),
          el("div", { class: "line actions" }, [again]),
        ]));
      }
    }

    search.addEventListener("input", () => { filters.q = search.value; draw(); });
    location.addEventListener("change", () => { filters.location = location.value; draw(); });
    skill.addEventListener("change", () => { filters.skill = skill.value; draw(); });
    sort.addEventListener("change", () => { filters.sort = sort.value; draw(); });
    reset.addEventListener("click", () => {
      Object.assign(filters, { q: "", location: "", skill: "", sort: "title" });
      fill();
      draw();
      search.focus();
    });

    function slash(e) {
      const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement.tagName) || document.activeElement.isContentEditable;
      if (e.key === "/" && !typing && !e.ctrlKey && !e.metaKey && !e.altKey) {
        e.preventDefault();
        search.focus();
      }
    }
    document.addEventListener("keydown", slash);
    load();
    return () => document.removeEventListener("keydown", slash);
  }

  router.add("/jobs", { title: "Jobs", render });
})();
