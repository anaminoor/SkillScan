/* Job detail (#/job/:id): score panel, skill radar, matched / partial / missing skills, bullet
   rewriter and resume-vs-job diff, with the previous and next job of the ranking. */
(function () {
  const { el, ring, store, label, emptyState, buildRadar, buildDiff, buildBullets,
    ranks, rankTag, jobHref, verdict, isYours, byImportance, banner, noticesFor } = window.SS;

  let radar = null;

  function stat(n, text, tone) {
    return el("div", { class: `stat ${tone}` }, [el("div", { class: "n", "data-count": String(n), text: String(n) }), el("div", { class: "label", text })]);
  }

  function step(m, rank, dir) {
    const arrow = dir === "prev" ? "‹" : "›";
    if (!m) {
      return el("span", { class: `step-link ${dir} off`, "aria-hidden": "true" }, [dir === "prev" ? `${arrow} First job` : `Last job ${arrow}`]);
    }
    const tag = isYours(m) ? "Your job" : `#${String(rank).padStart(2, "0")}`;
    return el("a", { class: `step-link ${dir}`, href: jobHref(m), rel: dir, "aria-label": `${dir === "prev" ? "Previous" : "Next"} job: ${m.title}` },
      dir === "prev"
        ? [el("span", { class: "arr", text: arrow }), el("span", { class: "t" }, [el("small", { text: tag }), m.title])]
        : [el("span", { class: "t" }, [el("small", { text: tag }), m.title]), el("span", { class: "arr", text: arrow })]);
  }

  function scorePanel(m, rank, total) {
    return el("section", { class: "score-panel panel hud", "aria-labelledby": "job-title" }, [
      el("div", { class: "score-head" }, [
        ring(m.score, true),
        el("div", { class: "score-copy" }, [
          isYours(m) ? rankTag(m) : el("div", { class: "rank" }, ["[ ", el("b", { text: `#${String(rank).padStart(2, "0")}` }), ` OF ${total} ]`]),
          el("h1", { id: "job-title", text: m.title }),
          el("div", { class: "co", text: m.company }),
          el("div", { class: "label verdict", text: verdict(m.score) }),
        ]),
      ]),
      el("div", { class: "stats four" }, [
        stat(m.matched_skills.length, "Matched", "ok"),
        stat(m.partial_skills.length, "Half credit", "warn"),
        stat(m.missing_skills.length, "Missing", "bad"),
        stat(m.critical_gaps.length, "Critical gaps", "bad"),
      ]),
    ]);
  }

  function skillsPanel(result, m) {
    const missing = [...m.missing_skills].sort(byImportance);
    const vias = new Set(m.partial_skills.map((p) => p.via));
    const tone = (s) => (m.matched_skills.includes(s) ? "ok" : vias.has(s) ? "warn" : "dim");
    return el("section", { class: "skills-panel panel", "aria-label": "Skills" }, [
      el("div", { class: "group" }, [
        el("h2", { class: "label group-head" }, ["[ ", el("b", { class: "bad", text: "MISSING" }), ` ] ${missing.length}`]),
        missing.length
          ? el("div", { class: "items" }, missing.map((g) =>
            el("div", { class: `item gap-${g.importance}` }, [
              el("div", { class: "row" }, [el("span", { class: "name", text: g.skill }), el("span", { class: `imp ${g.importance}`, text: g.importance })]),
              el("p", { class: "sug", text: g.suggestion }),
            ])))
          : el("p", { class: "empty", text: "No missing skills. Nice." }),
      ]),
      m.partial_skills.length ? el("div", { class: "group" }, [
        el("h2", { class: "label group-head" }, ["[ ", el("b", { class: "warn", text: "HALF CREDIT" }), ` ] ${m.partial_skills.length}`]),
        el("div", { class: "items" }, m.partial_skills.map((p) =>
          el("div", { class: "item partial-item" }, [
            el("div", { class: "row" }, [el("span", { class: "name", text: p.skill }), el("span", { class: `imp ${p.importance}`, text: p.importance })]),
            el("p", { class: "sug", text: p.basis === "learning"
              ? "Your resume says you are still learning this, or know the basics."
              : `Related to ${p.via} on your resume.` }),
          ]))),
      ]) : null,
      el("div", { class: "group" }, [
        el("h2", { class: "label group-head" }, ["[ ", el("b", { text: "MATCHED" }), ` ] ${m.matched_skills.length}`]),
        m.matched_skills.length
          ? el("div", { class: "skills" }, m.matched_skills.map((s) => el("span", { class: "chip ok", text: s })))
          : el("p", { class: "empty", text: "None of this job's skills is on your resume yet." }),
      ]),
      el("div", { class: "group" }, [
        el("h2", { class: "label group-head" }, ["[ ", el("b", { text: "YOUR SKILLS" }), " ]"]),
        el("div", { class: "skills" }, result.resume_skills.map((s) => el("span", { class: `chip ${tone(s)}`, text: s }))),
        el("div", { class: "legend", "aria-label": "Skill chip legend" }, [
          el("span", {}, [el("span", { class: "chip ok", text: "lit" }), " on this job's requirements"]),
          el("span", {}, [el("span", { class: "chip warn", text: "amber" }), " related or still learning: counts half"]),
          el("span", {}, [el("span", { class: "chip dim", text: "dim" }), " not asked for by this job"]),
        ]),
      ]),
    ]);
  }

  function notFound(id) {
    return el("section", { class: "empty-state panel hud" }, [
      label("NO SUCH JOB"),
      el("h1", { text: "This job is not in your results" }),
      el("p", { text: `No job "${id}" was ranked in this scan. Pick one from the results.` }),
      el("div", { class: "actions-row" }, [el("a", { class: "btn primary", href: "#/results", text: "Back to results" })]),
    ]);
  }

  const page = {
    title(params) {
      const m = store.match(params.id);
      return m ? m.title : "Job";
    },
    nav: "results",
    render(params) {
      const result = store.result;
      if (!result) {
        return emptyState("NO RESULTS", "Run a scan first",
          "Job details come from a scan, and results live only in this tab. Scan your resume, or look around with the sample data.", "job");
      }
      const i = result.matches.findIndex((x) => x.job_id === params.id);
      if (i < 0) return notFound(params.id);
      const m = result.matches[i];
      const rankOf = ranks(result);
      const prev = result.matches[i - 1];
      const next = result.matches[i + 1];

      radar = buildRadar(m);
      const bullets = buildBullets(m, store.decisions);
      const reworded = m.bullets.filter((b) => b.suggested !== b.original).length;

      return el("article", { class: "job-page" }, [
        el("nav", { class: "job-nav", "aria-label": "Jobs in this result" }, [
          el("a", { class: "crumb", href: "#/results" }, ["← ", "All results"]),
          el("span", { class: "pager" }, [
            prev ? el("a", { class: "mini", href: jobHref(prev), "aria-label": `Previous job: ${prev.title}`, text: "‹ Prev" })
              : el("span", { class: "mini off", "aria-hidden": "true", text: "‹ Prev" }),
            el("span", { class: "pos", text: `${i + 1} / ${result.matches.length}` }),
            next ? el("a", { class: "mini", href: jobHref(next), "aria-label": `Next job: ${next.title}`, text: "Next ›" })
              : el("span", { class: "mini off", "aria-hidden": "true", text: "Next ›" }),
          ]),
        ]),
        banner(noticesFor(result, store.jdSent).filter((n) => n.code !== "jd_unscored")),
        el("div", { class: "job-grid" }, [
          el("div", { class: "job-main" }, [
            scorePanel(m, rankOf.get(m.job_id), rankOf.size),
            el("section", { class: "panel radar-panel", "aria-label": "Skill radar" }, [
              el("div", { class: "label radar-head" }, ["[ ", el("b", { text: "SKILL RADAR" }), " ]"]),
              radar.node,
            ]),
          ]),
          skillsPanel(result, m),
        ]),
        el("section", { class: "job-section", "aria-labelledby": "bullets-title" }, [
          el("div", { class: "section-head" }, [
            el("div", { class: "label" }, ["[ ", el("b", { text: "BULLETS" }), ` ] ${reworded} reworded of ${m.bullets.length}`]),
            el("h2", { id: "bullets-title", text: "Your bullets, aimed at this job" }),
            el("p", { text: "Reworded only from what your resume already says: no new tools, numbers or titles. Accept the ones you will use." }),
          ]),
          el("div", { class: "bullet-list" }, bullets),
        ]),
        el("section", { class: "job-section", "aria-label": "Resume versus job description" }, [
          buildDiff(result.resume_text, m),
        ]),
        el("nav", { class: "job-steps", "aria-label": "Previous and next job" }, [
          step(prev, prev && rankOf.get(prev.job_id), "prev"),
          step(next, next && rankOf.get(next.job_id), "next"),
        ]),
      ]);
    },
    leave() {
      if (radar) radar.destroy();
      radar = null;
    },
  };

  window.SS = Object.assign(window.SS || {}, { jobPage: page });
})();
