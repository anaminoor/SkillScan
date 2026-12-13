/* Roadmap (#/roadmap): the skills missing across every analysed job, ranked by how many jobs need them
   weighted by importance (high 3, medium 2, low 1), with the skills you already have above them.
   Computed here, in the browser, from the result in memory. */
(function () {
  const { el, store, label, pageHead, emptyState, gapsAcross, strengths, motion } = window.SS;

  const JOBS_SHOWN = 4;
  const FILTERS = [
    { id: "all", text: "All" },
    { id: "high", text: "High" },
    { id: "medium", text: "Medium" },
    { id: "low", text: "Low" },
  ];
  let filter = "all"; // kept while the page is revisited; forgotten on reload

  function haveStrip(result) {
    const list = strengths(result);
    const n = result.matches.length;
    return el("section", { class: "have panel", "aria-labelledby": "have-title" }, [
      el("div", { class: "have-head" }, [
        el("h2", { class: "label", id: "have-title" }, ["[ ", el("b", { text: "SKILLS YOU ALREADY HAVE" }), ` ] ${list.length}`]),
        el("span", { class: "sub", text: `n/${n}: how many of the ${n} jobs each one counts for; ½ = half credit` }),
      ]),
      list.length
        ? el("ul", { class: "have-list" }, list.map((s) =>
          el("li", { class: `chip ${s.full ? "ok" : s.half ? "warn" : "dim"}` }, [
            s.skill,
            el("span", { class: "n", text: s.full ? `${s.full}/${n}` : s.half ? `½ ${s.half}/${n}` : `0/${n}` }),
            s.learning ? el("span", { class: "learning", text: "learning" }) : null,
          ])))
        : el("p", { class: "empty", text: "No skills were found on the resume." }),
    ]);
  }

  function gapCard(g, i, n) {
    const shown = g.jobs.slice(0, JOBS_SHOWN);
    const rest = g.jobs.slice(JOBS_SHOWN);
    const jobLink = (j) => el("li", {}, [
      el("i", { class: `dot ${j.importance}`, "aria-hidden": "true" }),
      el("a", { href: j.href, text: j.title }), el("span", { class: "co", text: ` · ${j.company}` }),
      el("span", { class: "visually-hidden", text: ` (${j.importance} importance)` }),
    ]);
    return el("li", { class: `gap-card panel imp-${g.importance}` }, [
      el("div", { class: "gap-top" }, [
        el("span", { class: "gap-rank", text: String(i + 1).padStart(2, "0") }),
        el("h3", { class: "gap-name", text: g.skill }),
        el("span", { class: `imp ${g.importance}`, text: g.importance }),
      ]),
      el("div", { class: "need" }, [
        el("span", {}, ["Needed by ", el("b", { text: `${g.count} of ${n}` }), ` ${n === 1 ? "job" : "jobs"}`]),
        el("span", { class: "weight", text: `weight ${g.weight}` }),
      ]),
      el("div", { class: "need-bar", "aria-hidden": "true" }, [el("i", { style: `width:${((g.count / n) * 100).toFixed(1)}%` })]),
      el("ul", { class: "gap-jobs" }, shown.map(jobLink)),
      rest.length ? el("details", { class: "more-jobs" }, [
        el("summary", { text: `+ ${rest.length} more` }),
        el("ul", { class: "gap-jobs" }, rest.map(jobLink)),
      ]) : null,
      g.suggestion ? el("p", { class: "gap-sug" }, [el("span", { class: "arrow", "aria-hidden": "true", text: "→ " }), g.suggestion]) : null,
    ]);
  }

  function gapsSection(result) {
    const all = gapsAcross(result);
    const n = result.matches.length;
    const listBox = el("div", { class: "gap-list-box" });
    const counts = { all: all.length };
    for (const f of FILTERS.slice(1)) counts[f.id] = all.filter((g) => g.importance === f.id).length;

    const buttons = FILTERS.map((f) => el("button", {
      class: "seg", type: "button", "aria-pressed": String(filter === f.id),
      onclick: () => { filter = f.id; paint(); },
    }, [f.text, el("span", { class: "count", text: String(counts[f.id]) })]));

    function paint() {
      buttons.forEach((b, i) => b.setAttribute("aria-pressed", String(FILTERS[i].id === filter)));
      const shown = filter === "all" ? all : all.filter((g) => g.importance === filter);
      listBox.replaceChildren(shown.length
        ? el("ol", { class: "gap-cards" }, shown.map((g) => gapCard(g, all.indexOf(g), n)))
        : el("p", { class: "empty", text: all.length ? "No gaps of this importance." : "No missing skills in any job. Nice." }));
      motion.reveal(listBox); // a new filter's cards appear in turn
    }
    paint();

    const wide = all.filter((g) => g.count * 2 >= n).length;
    return el("section", { class: "gaps-section", "aria-labelledby": "gaps-title" }, [
      el("div", { class: "gaps-bar" }, [
        el("div", {}, [
          el("h2", { class: "label", id: "gaps-title" }, ["[ ", el("b", { text: "SKILLS TO CLOSE THE GAP" }), ` ] ${all.length}`]),
          el("p", { class: "sub", text: wide
            ? `${wide} ${wide === 1 ? "is" : "are"} needed by half the jobs or more.`
            : "None is needed by half the jobs or more: these jobs differ in what they lack." }),
        ]),
        el("div", { class: "segs", role: "group", "aria-label": "Show gaps of importance" }, buttons),
      ]),
      listBox,
    ]);
  }

  const page = {
    title: "Roadmap",
    nav: "roadmap",
    render() {
      const result = store.result;
      if (!result) {
        return emptyState("NO ROADMAP", "Run a scan first",
          "The roadmap is built from a scan's results, which live only in this tab. Scan your resume, or look around with the sample data.", "roadmap");
      }
      const n = result.matches.length;
      return el("section", { class: "roadmap-page" }, [
        pageHead("ROADMAP", "Your skill roadmap",
          `The skills missing across all ${n} analysed ${n === 1 ? "job" : "jobs"}, ranked by how many jobs need them, ` +
          "weighted by importance: high 3, medium 2, low 1."),
        haveStrip(result),
        gapsSection(result),
      ]);
    },
  };

  window.SS = Object.assign(window.SS || {}, { roadmapPage: page });
})();
