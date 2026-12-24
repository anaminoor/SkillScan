/* Roadmap: every missing skill across the matched jobs, ranked by how many jobs need it, then by
   importance (summed weights: high 3, medium 2, low 1). */
(function () {
  const { el, tag, route, store, router, shell, roadmap, reportButton, countable } = window.SS;

  function row(g, i, total) {
    const share = g.jobs.length / total;
    // Rows rise into view as you scroll (motion.js): the bar fills and the numbers count up then.
    return el("li", { class: `road-row panel imp-${g.top}` }, [
      el("div", { class: "road-rank", text: String(i + 1).padStart(2, "0") }),
      el("div", { class: "road-main" }, [
        el("div", { class: "road-top" }, [
          el("h3", { class: "road-skill", text: g.skill }),
          el("span", { class: `imp ${g.top}`, text: `up to ${g.top}` }),
        ]),
        el("div", { class: "bar", role: "img", "aria-label": `Needed by ${g.jobs.length} of ${total} jobs` }, [
          el("span", { class: "bar-fill", style: `width:${Math.max(4, Math.round(share * 100))}%` }),
        ]),
        el("div", { class: "road-count" }, [
          el("b", {}, [countable(g.jobs.length), ` of ${total}`]), ` ${total === 1 ? "job needs" : "jobs need"} it`,
          el("span", { class: "dim" }, [" · weight ", countable(g.weight)]),
        ]),
        g.suggestion ? el("p", { class: "sug", text: g.suggestion }) : null,
        el("ul", { class: "road-jobs", "aria-label": `Jobs that need ${g.skill}` }, g.jobs.map((j) =>
          el("li", {}, [el("a", { href: route("job", j.job_id) }, [
            j.title, el("span", { class: `imp ${j.importance}`, text: ` ${j.importance}` }),
          ])]))),
      ]),
    ]);
  }

  function render(root) {
    const state = store.get();
    if (!state) {
      shell.needScan(root, "The roadmap ranks the skills your matched jobs ask for and your resume lacks.");
      return;
    }
    const total = state.data.matches.length;
    const gaps = roadmap(state.data.matches);
    root.append(el("section", { class: "page roadmap" }, [
      el("div", { class: "page-head" }, [
        el("div", {}, [
          tag("ROADMAP", `${gaps.length} ${gaps.length === 1 ? "skill" : "skills"} across ${total} ${total === 1 ? "job" : "jobs"}`),
          el("h1", { text: "What to learn next" }),
          el("p", { class: "lede", text: "Skills your matched jobs ask for and your resume does not show, " +
            "most-needed first. Ties go to the skill the jobs rate as more important." }),
        ]),
        el("div", { class: "head-actions" }, [
          el("a", { class: "btn ghost", href: "#/results", text: "Results" }),
          reportButton(state),
        ]),
      ]),
      gaps.length
        ? el("ol", { class: "road", "data-reveal-group": "" }, gaps.map((g, i) => row(g, i, total)))
        : el("div", { class: "panel empty" }, ["No missing skills across your matches. Nice."]),
    ]));
  }

  router.add("/roadmap", { title: "Roadmap", render });
})();
