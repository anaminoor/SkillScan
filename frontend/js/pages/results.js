/* Results: a summary of the scan and the ranked job cards. Each card opens its Job Detail. */
(function () {
  const { el, tag, ring, route, store, router, shell, isYours, ranks, roadmap, noticesFor, banner, reportButton } = window.SS;

  const TOP_GAPS = 3;
  const CARD_GAPS = 3; // missing skills previewed on a card

  function stat(n, label, cls) {
    return el("div", { class: `stat ${cls || ""}` }, [el("div", { class: "n", text: n }), el("div", { class: "label", text: label })]);
  }

  function summary(state) {
    const { data } = state;
    const scored = data.matches;
    const best = scored.reduce((a, b) => (b.score > a.score ? b : a), scored[0]);
    const avg = Math.round(scored.reduce((t, m) => t + m.score, 0) / scored.length);
    const gaps = roadmap(scored).slice(0, TOP_GAPS);
    const learning = new Set((data.learning_skills || []).map((s) => s.toLowerCase()));
    return el("div", { class: "summary panel fade-in" }, [
      el("div", { class: "stats four" }, [
        stat(scored.length, scored.length === 1 ? "Job ranked" : "Jobs ranked"),
        stat(best.score, "Best match", "ok"),
        stat(avg, "Average score"),
        stat(data.resume_skills.length, "Skills found"),
      ]),
      el("p", { class: "best" }, ["Best match: ", el("a", { href: route("job", best.job_id), text: best.title }),
        el("span", { class: "dim", text: ` · ${best.company}` })]),
      el("div", { class: "summary-cols" }, [
        el("div", {}, [
          tag("TOP GAPS", "across these jobs"),
          gaps.length
            ? el("ol", { class: "top-gaps" }, gaps.map((g) => el("li", {}, [
              el("span", { class: `chip bad imp-${g.top}`, text: g.skill }),
              el("span", { class: "dim", text: ` needed by ${g.jobs.length} of ${scored.length}` }),
            ])))
            : el("p", { class: "dim", text: "No missing skills. Nice." }),
          gaps.length ? el("a", { class: "more", href: "#/roadmap", text: "Full roadmap →" }) : null,
        ]),
        el("div", {}, [
          tag("YOUR SKILLS"),
          el("div", { class: "skills" }, data.resume_skills.map((s) =>
            el("span", { class: `chip ${learning.has(s.toLowerCase()) ? "warn" : "ok"}`, text: s,
              title: learning.has(s.toLowerCase()) ? "Still learning: counts half" : null }))),
        ]),
      ]),
    ]);
  }

  function card(m, place, i) {
    const missing = m.missing_skills.slice(0, CARD_GAPS);
    const more = m.missing_skills.length - missing.length;
    return el("li", {}, [el("a", {
      class: "card job-card fade-in", href: route("job", m.job_id), style: `animation-delay:${Math.min(i, 12) * 40}ms`,
      "aria-label": `${place === null ? "Your job" : `Rank ${place}`}: ${m.title} at ${m.company}, score ${m.score}`,
    }, [
      ring(m.score),
      el("div", { class: "card-body" }, [
        place === null
          ? el("div", { class: "rank yours" }, ["[ ", el("b", { text: "YOUR JOB" }), " ]"])
          : el("div", { class: "rank", text: `#${String(place).padStart(2, "0")}` }),
        el("div", { class: "title", text: m.title }),
        el("div", { class: "co", text: m.company }),
        el("div", { class: "meta" }, [
          el("span", { class: "m", text: `${m.matched_skills.length} matched` }), " · ",
          m.partial_skills.length ? el("span", { class: "p", text: `${m.partial_skills.length} partial` }) : null,
          m.partial_skills.length ? " · " : null,
          el("span", { class: "x", text: `${m.missing_skills.length} missing` }),
        ]),
        missing.length ? el("div", { class: "gap-chips" }, [
          ...missing.map((g) => el("span", { class: "chip bad small", text: g.skill })),
          more > 0 ? el("span", { class: "dim small-text", text: `+${more}` }) : null,
        ]) : null,
      ]),
      el("span", { class: "go", "aria-hidden": "true", text: "→" }),
    ])]);
  }

  function render(root) {
    const state = store.get();
    if (!state) {
      shell.needScan(root, "Results show here after a scan, ranked best first.");
      return;
    }
    const { data } = state;
    const yours = data.matches.some(isYours);
    const ranked = data.matches.length - (yours ? 1 : 0);
    const place = ranks(data.matches);
    root.append(el("section", { class: "page results" }, [
      el("div", { class: "page-head" }, [
        el("div", {}, [
          tag("RESULTS", `${yours ? "your job + " : ""}${ranked} ${ranked === 1 ? "job" : "jobs"} ranked`),
          el("h1", { text: "Your matches" }),
        ]),
        el("div", { class: "head-actions" }, [
          el("a", { class: "btn ghost", href: "#/roadmap", text: "Roadmap" }),
          reportButton(state),
          el("a", { class: "btn new-scan", href: "#/scan", text: "+ New scan" }),
        ]),
      ]),
      banner(noticesFor(state)),
      summary(state),
      tag("RANKED MATCHES", "best first · open a job for its analysis", "section-title", "h2"),
      el("ol", { class: "job-grid" }, data.matches.map((m, i) => card(m, place[i], i))),
    ]));
  }

  router.add("/results", { title: "Results", render });
})();
