/* Results (#/results): summary (best match, average score, jobs ranked, top gaps) and the ranked job
   cards, each linking to its detail page. Under 720px the list shows its top 3 until "Show all". */
(function () {
  const { el, ring, store, label, emptyState, banner, noticesFor, ranks, rankTag, jobHref, verdict, isYours, gapsAcross, byImportance,
    icon, newScan } = window.SS;

  const NARROW = window.matchMedia("(max-width: 720px)");
  const LIST_TOP = 3;
  const TOP_GAPS = 5;

  function plural(n, one, many) { return `${n} ${n === 1 ? one : many || one + "s"}`; }

  function summary(result) {
    const ms = result.matches;
    const best = ms.reduce((a, b) => (b.score > a.score ? b : a));
    const avg = Math.round(ms.reduce((s, m) => s + m.score, 0) / ms.length);
    const strong = ms.filter((m) => m.score >= 70).length;
    const mid = ms.filter((m) => m.score >= 45 && m.score < 70).length;
    const gaps = gapsAcross(result).slice(0, TOP_GAPS);

    return el("section", { class: "summary", "aria-label": "Summary" }, [
      el("a", { class: "tile best panel hud", href: jobHref(best) }, [
        label("BEST MATCH"),
        el("div", { class: "best-row" }, [
          ring(best.score, true),
          el("div", {}, [
            el("div", { class: "best-title", text: best.title }),
            el("div", { class: "co", text: best.company }),
            el("div", { class: "label verdict", text: verdict(best.score) }),
            el("span", { class: "go", text: "Open job →" }),
          ]),
        ]),
      ]),
      el("div", { class: "tile panel" }, [
        label("AVERAGE SCORE"),
        el("div", { class: "big" }, [el("span", { "data-count": String(avg), text: String(avg) }), el("span", { class: "of", text: "/100" })]),
        el("div", { class: "meter", "aria-hidden": "true" }, [el("i", { style: `width:${avg}%` })]),
        el("div", { class: "sub", text: `across ${plural(ms.length, "job")}` }),
      ]),
      el("div", { class: "tile panel" }, [
        label("JOBS RANKED"),
        el("div", { class: "big" }, [el("span", { "data-count": String(ms.length), text: String(ms.length) })]),
        el("div", { class: "sub bands" }, [
          el("span", { class: "hi", text: `${strong} strong` }), " · ",
          el("span", { class: "mid", text: `${mid} partial` }), " · ",
          el("span", { class: "lo", text: `${ms.length - strong - mid} weak` }),
        ]),
      ]),
      el("div", { class: "tile gaps-tile panel" }, [
        label("TOP GAPS"),
        gaps.length
          ? el("ol", { class: "top-gaps" }, gaps.map((g) =>
            el("li", {}, [
              el("span", { class: `name imp-${g.importance}`, text: g.skill }),
              el("span", { class: "count", text: `${g.count} of ${ms.length}` }),
            ])))
          : el("p", { class: "sub", text: "No missing skills in any job. Nice." }),
        gaps.length ? el("a", { class: "more", href: "#/roadmap", text: "Full roadmap →" }) : null,
      ]),
    ]);
  }

  function card(m, rank) {
    const missing = [...m.missing_skills].sort(byImportance);
    return el("li", {}, [
      el("a", {
        class: `card job-card ${isYours(m) ? "yours" : ""}`, href: jobHref(m),
        "aria-label": `${isYours(m) ? "Your job" : `Rank ${rank}`}: ${m.title} at ${m.company}, score ${m.score}`,
      }, [
        ring(m.score),
        el("div", { class: "card-body" }, [
          rankTag(m, rank),
          el("div", { class: "title", text: m.title }),
          el("div", { class: "co", text: m.company }),
          el("div", { class: "meta" }, [
            el("span", { class: "m", text: `${m.matched_skills.length} matched` }), " · ",
            m.partial_skills.length ? el("span", { class: "p", text: `${m.partial_skills.length} partial` }) : null,
            m.partial_skills.length ? " · " : null,
            el("span", { class: "x", text: `${m.missing_skills.length} missing` }),
          ]),
          missing.length ? el("div", { class: "card-gaps" }, missing.slice(0, 3).map((g) =>
            el("span", { class: `chip gap ${g.importance}`, text: g.skill }))) : null,
        ]),
        el("span", { class: "arrow", "aria-hidden": "true", text: "›" }),
      ]),
    ]);
  }

  function list(result) {
    const rankOf = ranks(result);
    const cards = el("ol", { class: "job-cards", id: "job-cards" },
      result.matches.map((m) => card(m, rankOf.get(m.job_id))));
    const n = result.matches.length;
    if (n <= LIST_TOP) return [cards];
    const toggle = el("button", { class: "btn ghost cards-toggle", type: "button", "aria-controls": "job-cards" });
    const show = (all) => {
      cards.classList.toggle("collapsed", !all);
      toggle.setAttribute("aria-expanded", String(all));
      toggle.textContent = all ? `Show top ${LIST_TOP}` : `Show all ${n} jobs`;
    };
    toggle.addEventListener("click", () => show(cards.classList.contains("collapsed")));
    show(!NARROW.matches);
    return [cards, toggle];
  }

  /** Where to go from here: the best match, the roadmap, a targeted scan. */
  function nextSteps(result) {
    const best = result.matches.reduce((a, b) => (b.score > a.score ? b : a));
    const gaps = gapsAcross(result).length;
    const card = (href, ico, title, text, onclick) => el("a", { class: "next-card panel", href, onclick }, [
      el("span", { class: "ico-box" }, [icon(ico)]),
      el("div", {}, [el("h3", { text: title }), el("p", { text })]),
    ]);
    return el("section", { class: "next-steps", "aria-labelledby": "next-title" }, [
      el("h2", { class: "label", id: "next-title" }, ["[ ", el("b", { text: "NEXT STEPS" }), " ]"]),
      el("div", { class: "next-cards" }, [
        card(jobHref(best), "target", "Open your best match", `${best.title}: what it still needs, and your bullets reworded for it.`),
        card("#/roadmap", "radar", "Plan what to learn", gaps
          ? `${gaps} ${gaps === 1 ? "skill" : "skills"} to close the gap, ranked across all ${result.matches.length} jobs.`
          : "No gaps in any job: see the skills you already have."),
        card("#/scan", "pen", "Target a specific job", "Paste a job description with your resume, and it is scored first.",
          (e) => { e.preventDefault(); newScan(); }),
      ]),
    ]);
  }

  const page = {
    title: "Results",
    nav: "results",
    render() {
      const result = store.result;
      if (!result) {
        return emptyState("NO RESULTS", "Run a scan first",
          "Results live only in this tab and are gone after a reload. Scan your resume, or look around with the sample data.", "results");
      }
      const yours = result.matches.some(isYours);
      const ranked = result.matches.length - (yours ? 1 : 0);
      return el("section", { class: "results-page" }, [
        el("header", { class: "page-head" }, [
          label("RESULTS", store.live ? "live analysis" : "sample data"),
          el("h1", { text: `${yours ? "Your job + " : ""}${plural(ranked, "job")} ranked` }),
          el("p", {
            class: "lede",
            text: "Each score is the share of a job's skills your resume covers, weighted by importance. " +
              "Open a job for its gaps, radar, diff and reworded bullets.",
          }),
        ]),
        banner(noticesFor(result, store.jdSent)),
        summary(result),
        el("div", { class: "list-head" }, [label("RANKED MATCHES")]),
        ...list(result),
        nextSteps(result),
      ]);
    },
  };

  window.SS = Object.assign(window.SS || {}, { resultsPage: page });
})();
