/* What the result pages share: the notices banner, verdicts, ranks and the roadmap of gaps. */
(function () {
  const { el, tag, PASTED_JOB_ID } = window.SS;

  const WEIGHTS = { high: 3, medium: 2, low: 1 }; // as backend/schemas.py WEIGHTS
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

  function verdict(score) {
    if (score >= 80) return "Strong match";
    if (score >= 60) return "Good match, a few gaps";
    if (score >= 45) return "Partial match";
    return "Weak match";
  }

  /** The notices to show for a stored result: the API's, plus one when a pasted job went unscored. */
  function noticesFor(state) {
    const notices = [...(state.data.notices || [])];
    if (state.how.jdSent && !state.data.matches.some(isYours)) notices.unshift(JD_UNSCORED);
    return notices;
  }

  /** How the result was made, when the user should know: a small banner. */
  function banner(notices) {
    if (!notices.length) return document.createDocumentFragment(); // append() would print a null
    return el("div", { class: "notices fade-in", role: "status" }, notices.map((n) =>
      el("div", { class: `notice-item ${n.code}` }, [
        tag(NOTICE_LABELS[n.code] || "NOTE"),
        el("span", { class: "msg", text: n.message }),
      ])
    ));
  }

  /** "#01"... in rank order, with the pasted job unnumbered: one label per match. */
  function ranks(matches) {
    let n = 0;
    return matches.map((m) => (isYours(m) ? null : ++n));
  }

  /** Every missing skill across the matches: most jobs first, then by summed importance weight. */
  function roadmap(matches) {
    const bySkill = new Map();
    for (const m of matches) {
      for (const g of m.missing_skills) {
        const key = g.skill.toLowerCase();
        if (!bySkill.has(key)) bySkill.set(key, { skill: g.skill, jobs: [], weight: 0, top: "low", suggestion: "" });
        const row = bySkill.get(key);
        row.jobs.push({ job_id: m.job_id, title: m.title, company: m.company, importance: g.importance });
        row.weight += WEIGHTS[g.importance] || 0;
        if ((WEIGHTS[g.importance] || 0) > WEIGHTS[row.top]) row.top = g.importance;
        if (!row.suggestion && g.suggestion) row.suggestion = g.suggestion;
      }
    }
    return [...bySkill.values()].sort((a, b) =>
      b.jobs.length - a.jobs.length || b.weight - a.weight || a.skill.localeCompare(b.skill));
  }

  window.SS = Object.assign(window.SS || {}, { WEIGHTS, isYours, verdict, noticesFor, banner, ranks, roadmap });
})();
