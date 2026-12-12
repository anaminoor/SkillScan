/* What the pages read off a result: ranks, verdicts, notices, and gaps and strengths across jobs. */
(function () {
  const { el, PASTED_JOB_ID } = window.SS;

  const WEIGHTS = { high: 3, medium: 2, low: 1 }; // as in backend/schemas.py
  const IMPORTANCE = ["high", "medium", "low"];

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

  /** job_id -> rank (1, 2, ...) in the result's order; your pasted job has none. */
  function ranks(result) {
    const out = new Map();
    let n = 0;
    for (const m of result.matches) if (!isYours(m)) out.set(m.job_id, ++n);
    return out;
  }

  /** [ YOUR JOB ] or #03 */
  function rankTag(m, rank) {
    return isYours(m)
      ? el("div", { class: "rank yours" }, ["[ ", el("b", { text: "YOUR JOB" }), " ]"])
      : el("div", { class: "rank", text: `#${String(rank).padStart(2, "0")}` });
  }

  function jobHref(m) { return `#/job/${encodeURIComponent(m.job_id)}`; }

  /** The result's notices, plus the page's own when a pasted job could not be scored. */
  function noticesFor(result, jdSent) {
    const notices = [...(result.notices || [])];
    if (jdSent && !result.matches.some(isYours)) notices.unshift(JD_UNSCORED);
    return notices;
  }

  /** How the result was made, when the user should know: a small amber banner. */
  function banner(notices) {
    if (!notices.length) return document.createDocumentFragment(); // append() would print a null
    return el("div", { class: "notices", role: "status" }, notices.map((n) =>
      el("div", { class: `notice-item ${n.code}` }, [
        el("span", { class: "label" }, ["[ ", el("b", { text: NOTICE_LABELS[n.code] || "NOTE" }), " ]"]),
        el("span", { class: "msg", text: n.message }),
      ])
    ));
  }

  function byImportance(a, b) { return IMPORTANCE.indexOf(a.importance) - IMPORTANCE.indexOf(b.importance); }

  /** Missing skills across every analysed job, ranked by the sum of their importance weights, then by
      how many jobs ask, then by name. Each: { skill, weight, count, importance (the highest), jobs, suggestion }. */
  function gapsAcross(result) {
    const byKey = new Map();
    result.matches.forEach((m) => {
      for (const g of m.missing_skills) {
        const key = g.skill.toLowerCase();
        if (!byKey.has(key)) byKey.set(key, { skill: g.skill, weight: 0, count: 0, importance: g.importance, jobs: [], suggestion: g.suggestion });
        const agg = byKey.get(key);
        if (agg.jobs.some((j) => j.job_id === m.job_id)) continue; // one job counts once
        agg.weight += WEIGHTS[g.importance] || 1;
        agg.count += 1;
        agg.jobs.push({ job_id: m.job_id, title: m.title, company: m.company, importance: g.importance, href: jobHref(m) });
        if (IMPORTANCE.indexOf(g.importance) < IMPORTANCE.indexOf(agg.importance)) {
          agg.importance = g.importance;
          agg.suggestion = g.suggestion; // the advice of the job that needs it most
        }
      }
    });
    return [...byKey.values()].sort((a, b) =>
      b.weight - a.weight || b.count - a.count || a.skill.localeCompare(b.skill));
  }

  /** Your skills, each with how many analysed jobs it counts for in full and in half. */
  function strengths(result) {
    const learning = new Set((result.learning_skills || []).map((s) => s.toLowerCase()));
    return (result.resume_skills || []).map((skill) => {
      const key = skill.toLowerCase();
      let full = 0;
      let half = 0;
      for (const m of result.matches) {
        if (m.matched_skills.some((s) => s.toLowerCase() === key)) full += 1;
        else if (m.partial_skills.some((p) => p.via.toLowerCase() === key)) half += 1;
      }
      return { skill, full, half, learning: learning.has(key) };
    }).sort((a, b) => b.full - a.full || b.half - a.half || a.skill.localeCompare(b.skill));
  }

  window.SS = Object.assign(window.SS || {}, {
    WEIGHTS, isYours, verdict, ranks, rankTag, jobHref, noticesFor, banner, byImportance, gapsAcross, strengths,
  });
})();
