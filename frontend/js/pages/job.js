/* Job Detail: score, radar, matched / partial / missing skills, the resume vs JD diff, the
   bullet rewriter, and the previous and next job in rank order. */
(function () {
  const { el, tag, ring, route, store, router, shell, isYours, ranks, verdict, buildRadar, buildDiff, buildBullets,
    reportButton } = window.SS;

  const ORDER = { high: 0, medium: 1, low: 2 };

  function stat(n, label, cls) {
    return el("div", { class: `stat ${cls}` }, [el("div", { class: "n", text: n }), el("div", { class: "label", text: label })]);
  }

  function skillList(name, cls, items, empty) {
    return el("div", { class: `skill-list ${cls}` }, [
      tag(name, String(items.length)),
      items.length ? el("ul", {}, items) : el("p", { class: "empty", text: empty }),
    ]);
  }

  function lists(m) {
    // Each item names its skill (data-skill) and takes focus, to light its point on the radar.
    const item = (cls, skill, children) => el("li", { class: `item ${cls}`, "data-skill": skill, tabindex: "0" }, children);
    const matched = m.matched_skills.map((s) => item("matched-item", s, [el("span", { class: "name", text: s })]));
    const partial = m.partial_skills.map((p) => item("partial-item", p.skill, [
      el("div", { class: "row" }, [el("span", { class: "name", text: p.skill }), el("span", { class: "imp medium", text: "half credit" })]),
      el("p", { class: "sug", text: p.basis === "learning"
        ? "Your resume says you are still learning this, or know the basics."
        : `Related to ${p.via} on your resume.` }),
    ]));
    const missing = [...m.missing_skills].sort((a, b) => ORDER[a.importance] - ORDER[b.importance]).map((g) =>
      item(`gap-${g.importance}`, g.skill, [
        el("div", { class: "row" }, [el("span", { class: "name", text: g.skill }), el("span", { class: `imp ${g.importance}`, text: g.importance })]),
        el("p", { class: "sug", text: g.suggestion }),
      ]));
    return el("div", { class: "skill-lists" }, [
      skillList("MATCHED", "ok", matched, "None of this job's skills are on your resume yet."),
      skillList("PARTIAL", "warn", partial, "No half-credit skills."),
      skillList("MISSING", "bad", missing, "No missing skills. Nice."),
    ]);
  }

  /** A skill in the lists and its point on the radar light each other, on hover or focus. */
  function linkRadar(panel, radar) {
    const items = [...panel.querySelectorAll("li[data-skill]")];
    const light = (skill) => items.forEach((li) => li.classList.toggle("lit", skill !== null && li.dataset.skill === skill));
    items.forEach((li) => {
      const on = () => { light(li.dataset.skill); radar.highlight(li.dataset.skill); };
      const off = () => { light(null); radar.highlight(null); };
      li.addEventListener("pointerenter", (e) => { if (e.pointerType !== "touch") on(); });
      li.addEventListener("pointerleave", off);
      li.addEventListener("focus", on);
      li.addEventListener("blur", off);
    });
    radar.onHover((skill) => light(skill));
  }

  function pager(matches, index, place) {
    const link = (i, dir) => {
      if (i < 0 || i >= matches.length) return el("span", { class: `pager-link ${dir} off`, "aria-hidden": "true" });
      const m = matches[i];
      return el("a", { class: `pager-link ${dir}`, href: route("job", m.job_id), rel: dir === "prev" ? "prev" : "next" }, [
        el("span", { class: "label", text: dir === "prev" ? "← Previous" : "Next →" }),
        el("span", { class: "t", text: m.title }),
        el("span", { class: "dim", text: `${place[i] === null ? "Your job" : `#${place[i]}`} · ${m.score}` }),
      ]);
    };
    return el("nav", { class: "pager", "aria-label": "Other jobs" }, [link(index - 1, "prev"), link(index + 1, "next")]);
  }

  function render(root, params) {
    const state = store.get();
    if (!state) {
      shell.needScan(root, "Each job's analysis shows here after a scan.");
      return null;
    }
    const found = store.find(params.id);
    if (!found) {
      root.append(el("section", { class: "page empty-state" }, [
        tag("NOT FOUND"),
        el("h1", { text: "This job is not in your results" }),
        el("p", { class: "lede", text: "It may be from an earlier scan. Pick a job from your current results." }),
        el("div", { class: "buttons" }, [el("a", { class: "btn", href: "#/results", text: "Back to results" })]),
      ]));
      return null;
    }
    const { match: m, index } = found;
    const { data } = state;
    const place = ranks(data.matches);
    const radar = buildRadar(m);
    const listsPanel = el("div", { class: "panel lists-panel" }, [lists(m)]);
    linkRadar(listsPanel, radar);
    const diff = buildDiff(data.resume_text, m);
    diff.setAttribute("data-reveal", "");

    root.append(el("section", { class: "page job" }, [
      el("div", { class: "page-head" }, [
        el("a", { class: "back", href: "#/results", text: "← All results" }),
        el("div", { class: "head-actions" }, [
          el("span", { class: "label", text: `Job ${index + 1} of ${data.matches.length}` }),
          reportButton(state),
        ]),
      ]),
      el("div", { class: "job-head panel fade-in" }, [
        ring(m.score, true, 150),
        el("div", { class: "job-title" }, [
          tag(isYours(m) ? "YOUR JOB" : `RANK #${String(place[index]).padStart(2, "0")}`),
          el("h1", { text: m.title }),
          el("div", { class: "co", text: m.company }),
          el("div", { class: "label verdict", text: verdict(m.score) }),
        ]),
        el("div", { class: "stats" }, [
          stat(m.matched_skills.length, "Matched", "ok"),
          stat(m.missing_skills.length, "Missing", "bad"),
          stat(m.critical_gaps.length, "Critical gaps", "warn"),
        ]),
      ]),
      el("div", { class: "job-grid-2", "data-reveal-group": "" }, [
        el("div", { class: "panel radar-panel" }, [tag("SKILL RADAR", null, "radar-head"), radar.node]),
        listsPanel,
      ]),
      diff,
      el("div", { class: "panel bullets-panel", "data-reveal": "" }, [
        tag("BULLET REWRITER", "your own lines, reworded for this job"),
        buildBullets(m, state),
      ]),
      pager(data.matches, index, place),
    ]));
    return () => radar.destroy();
  }

  router.add("/job/:id", {
    title(params) {
      const found = store.find(params.id);
      return found ? found.match.title : "Job";
    },
    render,
  });
})();
