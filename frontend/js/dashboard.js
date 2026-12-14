/* Results dashboard: notices | ranked cards | overview | GAPS / MATCHED / BULLETS tabs | diff. */
(function () {
  const { el, clear, ring, buildRadar, buildDiff, buildBullets, reducedMotion, PASTED_JOB_ID } = window.SS;
  let activeRadar = null;

  // One column (as in app.css): the selected job's overview and radar come first, and the job
  // list shows its top LIST_TOP until "show all".
  const NARROW = window.matchMedia("(max-width: 720px)");
  const LIST_TOP = 3;

  const TABS = ["gaps", "matched", "bullets"];
  // Labels for the API's notice codes, and for the page's own "jd_unscored".
  const NOTICE_LABELS = {
    skills_by_keyword: "KEYWORD SKILLS",
    rewrites_unavailable: "REWRITES UNAVAILABLE",
    fallback_model: "FALLBACK MODEL",
    deadline: "TIME LIMIT",
    jd_unscored: "YOUR JOB",
  };
  const JD_UNSCORED = {
    code: "jd_unscored",
    message: "Your job description names no skill SkillScan recognises, so it could not be scored. " +
      "The jobs below come from the job index.",
  };

  function isYours(m) { return m.job_id === PASTED_JOB_ID; }

  /** How the result was made, when the user should know: a small banner over the results. */
  function banner(notices) {
    if (!notices.length) return document.createDocumentFragment(); // append() would print a null
    return el("div", { class: "notices fade-in", role: "status" }, notices.map((n) =>
      el("div", { class: `notice-item ${n.code}` }, [
        el("span", { class: "label" }, ["[ ", el("b", { text: NOTICE_LABELS[n.code] || "NOTE" }), " ]"]),
        el("span", { class: "msg", text: n.message }),
      ])
    ));
  }

  function verdict(score) {
    if (score >= 80) return "Strong match";
    if (score >= 60) return "Good match, a few gaps";
    if (score >= 45) return "Partial match";
    return "Weak match";
  }

  /** how: { live, jdSent }. data.matches is ordered: your pasted job first, then by score. */
  function build(root, data, onBack, how) {
    how = how || { live: true, jdSent: false };
    clear(root);
    if (activeRadar) activeRadar.destroy();
    let selected = 0;
    let tab = "gaps";
    const decisions = {};

    const cards = el("div", { class: "cards", id: "cards" });
    const more = data.matches.length - LIST_TOP;
    const listToggle = more > 0 ? el("button", {
      class: "btn ghost cards-toggle", type: "button", "aria-controls": "cards",
      onclick: () => showAll(cards.classList.contains("collapsed")),
    }) : null;
    function showAll(all) {
      cards.classList.toggle("collapsed", !all);
      listToggle.setAttribute("aria-expanded", String(all));
      listToggle.textContent = all ? `Show top ${LIST_TOP}` : `Show all ${data.matches.length} jobs`;
    }
    const overview = el("div", { class: "overview panel" });
    const detail = el("div", { class: "detail panel" });

    function buildCards() {
      let rank = 0;
      data.matches.forEach((m, i) => {
        const place = isYours(m)
          ? el("div", { class: "rank yours" }, ["[ ", el("b", { text: "YOUR JOB" }), " ]"])
          : el("div", { class: "rank", text: `#${String(++rank).padStart(2, "0")}` });
        const card = el("button", {
          class: "card fade-in", style: `animation-delay:${i * 50}ms`,
          "aria-pressed": String(i === selected),
          onclick: () => {
            selected = i;
            render();
            if (NARROW.matches) overviewCol.scrollIntoView({ behavior: reducedMotion() ? "auto" : "smooth", block: "start" });
          },
        }, [
          ring(m.score),
          el("div", {}, [
            place,
            el("div", { class: "title", text: m.title }),
            el("div", { class: "co", text: m.company }),
            el("div", { class: "meta" }, [
              el("span", { class: "m", text: `${m.matched_skills.length} matched` }), " · ",
              m.partial_skills.length ? el("span", { class: "p", text: `${m.partial_skills.length} partial` }) : null,
              m.partial_skills.length ? " · " : null,
              el("span", { class: "x", text: `${m.missing_skills.length} missing` }),
            ]),
          ]),
        ]);
        cards.append(card);
      });
    }
    function markSelected() {
      [...cards.children].forEach((c, i) => c.setAttribute("aria-pressed", String(i === selected)));
    }

    function renderOverview() {
      const m = data.matches[selected];
      const vias = new Set(m.partial_skills.map((p) => p.via));
      const tone = (s) => (m.matched_skills.includes(s) ? "ok" : vias.has(s) ? "warn" : "dim");
      clear(overview).append(
        el("div", { class: "label" }, ["[ ", el("b", { text: isYours(m) ? "YOUR JOB" : "TARGET" }), " ]"]),
        el("div", { class: "head fade-in", style: "margin-top:12px" }, [
          ring(m.score, true),
          el("div", {}, [
            el("h2", { text: m.title }),
            el("div", { class: "co", text: m.company }),
            el("div", { class: "label verdict", text: verdict(m.score) }),
          ]),
        ]),
        el("div", { class: "stats" }, [
          el("div", { class: "stat ok" }, [el("div", { class: "n", text: m.matched_skills.length }), el("div", { class: "label", text: "Matched" })]),
          el("div", { class: "stat bad" }, [el("div", { class: "n", text: m.missing_skills.length }), el("div", { class: "label", text: "Missing" })]),
          el("div", { class: "stat warn" }, [el("div", { class: "n", text: m.critical_gaps.length }), el("div", { class: "label", text: "Critical gaps" })]),
        ]),
        el("div", { class: "label", text: "[ YOUR SKILLS ]" }),
        el("div", { class: "skills" }, data.resume_skills.map((s) =>
          el("span", { class: `chip ${tone(s)}`, text: s })
        )),
        el("div", { class: "legend", "aria-label": "Skill chip legend" }, [
          el("span", {}, [el("span", { class: "chip ok", text: "lit" }), " on this job's requirements"]),
          el("span", {}, [el("span", { class: "chip warn", text: "amber" }), " related or still learning: counts half"]),
          el("span", {}, [el("span", { class: "chip dim", text: "dim" }), " not asked for by this job"]),
        ])
      );
    }

    function panelGaps(m) {
      if (!m.missing_skills.length) return [el("div", { class: "empty", text: "No missing skills. Nice." })];
      return m.missing_skills.map((g) =>
        el("div", { class: `item gap-${g.importance} fade-in` }, [
          el("div", { class: "row" }, [
            el("span", { class: "name", text: g.skill }),
            el("span", { class: `imp ${g.importance}`, text: g.importance }),
          ]),
          el("p", { class: "sug", text: g.suggestion }),
        ])
      );
    }
    function panelMatched(m) {
      if (!m.matched_skills.length && !m.partial_skills.length) return [el("div", { class: "empty", text: "No matched skills." })];
      const full = m.matched_skills.map((s) =>
        el("div", { class: "item matched-item fade-in" }, [el("span", { class: "name", text: s })])
      );
      const half = m.partial_skills.map((p) =>
        el("div", { class: "item partial-item fade-in" }, [
          el("div", { class: "row" }, [
            el("span", { class: "name", text: p.skill }),
            el("span", { class: "imp medium", text: "half credit" }),
          ]),
          el("p", { class: "sug", text: p.basis === "learning"
            ? "Your resume says you are still learning this, or know the basics."
            : `Related to ${p.via} on your resume.` }),
        ])
      );
      return [...full, ...half];
    }
    function panelBullets(m) { return buildBullets(m, decisions); }

    function renderDetail() {
      const m = data.matches[selected];
      const counts = { gaps: m.missing_skills.length, matched: m.matched_skills.length + m.partial_skills.length, bullets: m.bullets.length };
      const tabbar = el("div", { class: "tabs", role: "tablist" }, TABS.map((t) =>
        el("button", {
          class: "tab", role: "tab", id: `tab-${t}`, "aria-selected": String(t === tab), "aria-controls": "tabpanel",
          onclick: () => { tab = t; renderDetail(); },
          onkeydown: (e) => {
            const d = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
            if (!d) return;
            tab = TABS[(TABS.indexOf(t) + d + TABS.length) % TABS.length];
            renderDetail();
            document.getElementById(`tab-${tab}`).focus();
          },
        }, [t.toUpperCase(), el("span", { class: "count", text: counts[t] })])
      ));
      const body = { gaps: panelGaps, matched: panelMatched, bullets: panelBullets }[tab](m);
      clear(detail).append(tabbar, el("div", { class: "tabpanel", id: "tabpanel", role: "tabpanel", "aria-labelledby": `tab-${tab}` }, body));
    }

    const radar = buildRadar(data.matches[0]);
    activeRadar = radar;
    const radarPanel = el("div", { class: "panel radar-panel" }, [
      el("div", { class: "label radar-head" }, ["[ ", el("b", { text: "SKILL RADAR" }), " ]"]),
      radar.node,
    ]);
    const diffSlot = el("div", { class: "diff-slot" });

    function renderDiff() {
      clear(diffSlot).append(buildDiff(data.resume_text, data.matches[selected]));
    }

    function render() {
      markSelected(); renderOverview(); renderDetail();
      radar.update(data.matches[selected]);
      renderDiff();
    }

    const overviewCol = el("div", { class: "col-overview" }, [
      el("div", { class: "col-head label", text: "[ OVERVIEW ]" }), overview, radarPanel,
    ]);
    const yours = data.matches.some(isYours);
    const ranked = data.matches.length - (yours ? 1 : 0);
    const notices = [...(data.notices || [])];
    if (how.jdSent && !yours) notices.unshift(JD_UNSCORED);
    root.append(
      el("div", { class: "dash-bar" }, [
        el("div", { class: "label" }, ["[ ", el("b", { text: "RESULTS" }), " ] ",
          `${yours ? "your job + " : ""}${ranked} ${ranked === 1 ? "job" : "jobs"} ranked`]),
        el("button", { class: "btn new-scan", type: "button", text: "+ New scan", onclick: onBack }),
      ]),
      banner(notices),
      el("div", { class: "dash" }, [
        el("div", { class: "col-cards" }, [el("div", { class: "col-head label", text: "[ RANKED MATCHES ]" }), cards, listToggle]),
        overviewCol,
        el("div", { class: "col-detail" }, [el("div", { class: "col-head label", text: "[ ANALYSIS ]" }), detail]),
      ]),
      diffSlot
    );
    buildCards();
    if (listToggle) showAll(false);
    render();
  }

  window.SS = Object.assign(window.SS || {}, { buildDashboard: build });
})();
