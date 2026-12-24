/* Download report: a Markdown file built in the browser from the result in memory. Nothing is
   sent anywhere; the object URL is revoked straight after the download starts. The full resume
   text is left out: only skills, scores, gaps and the bullet suggestions. */
(function () {
  const { el, isYours, ranks, roadmap } = window.SS;

  const FILE_NAME = "skillscan-report.md";

  /** One line of Markdown text: no line breaks, and the characters that would start markup escaped. */
  function md(text) {
    return String(text).replace(/\s+/g, " ").trim().replace(/([\\`*_[\]<>#|])/g, "\\$1");
  }
  function list(items) {
    return items.length ? items.map(md).join(", ") : "none";
  }

  function build(state, now) {
    const { data, how, decisions } = state;
    const rank = ranks(data.matches);
    const out = [];
    out.push("# SkillScan report", "");
    out.push(`Generated ${(now || new Date()).toISOString().slice(0, 10)} from ${how.live ? "a live analysis" : "the sample data"}.`);
    out.push("Suggested bullets only reword lines from your resume. Compare each with the original before using it.", "");

    out.push("## Your skills", "", list(data.resume_skills), "");
    if (data.learning_skills && data.learning_skills.length) {
      out.push(`Counted half, as still learning: ${list(data.learning_skills)}`, "");
    }
    if (data.notices && data.notices.length) {
      out.push("## Notes on this result", "");
      data.notices.forEach((n) => out.push(`- ${md(n.message)}`));
      out.push("");
    }

    out.push("## Ranked jobs", "", "| Rank | Job | Company | Score | Matched | Partial | Missing |", "|---|---|---|---|---|---|---|");
    data.matches.forEach((m, i) => {
      out.push(`| ${isYours(m) ? "Your job" : rank[i]} | ${md(m.title)} | ${md(m.company)} | ${m.score} | ` +
        `${m.matched_skills.length} | ${m.partial_skills.length} | ${m.missing_skills.length} |`);
    });
    out.push("");

    const gaps = roadmap(data.matches);
    out.push("## Roadmap: skills to learn", "");
    if (!gaps.length) out.push("No missing skills across these jobs.");
    gaps.forEach((g, i) => {
      out.push(`${i + 1}. **${md(g.skill)}**: needed by ${g.jobs.length} of ${data.matches.length} jobs, up to ${g.top} importance.` +
        (g.suggestion ? ` ${md(g.suggestion)}` : ""));
    });
    out.push("");

    data.matches.forEach((m, i) => {
      out.push(`## ${isYours(m) ? "Your job" : `#${rank[i]}`}: ${md(m.title)}, ${md(m.company)} (score ${m.score})`, "");
      out.push(`- Matched: ${list(m.matched_skills)}`);
      out.push(`- Partial (half credit): ${list(m.partial_skills.map((p) =>
        p.basis === "learning" ? `${p.skill} (still learning)` : `${p.skill} (via ${p.via})`))}`);
      out.push(`- Missing: ${list(m.missing_skills.map((g) => `${g.skill} (${g.importance})`))}`);
      if (m.critical_gaps.length) out.push(`- Critical gaps: ${list(m.critical_gaps)}`);
      const bullets = (state.tailored && state.tailored[m.job_id]) || m.bullets;
      if (bullets.length) {
        out.push("", "### Bullets", "");
        bullets.forEach((b, j) => {
          const choice = decisions[`${m.job_id}:${j}`];
          if (b.suggested === b.original) {
            const how = { relevant: "already relevant", original: "not tailored yet" }[b.status] || "kept as written";
            out.push(`- ${md(b.original)} (${how})`);
          } else {
            out.push(`- Original: ${md(b.original)}`);
            out.push(`  - Reworded${choice ? ` (${choice})` : ""}: ${md(b.suggested)}`);
          }
        });
      }
      out.push("");
    });
    return out.join("\n");
  }

  function download(state) {
    const blob = new Blob([build(state)], { type: "text/markdown;charset=utf-8" });
    const url = URL.createObjectURL(blob);
    const a = el("a", { href: url, download: FILE_NAME, class: "hidden" });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 0);
  }

  /** The "Download report" button for a page. */
  function reportButton(state) {
    return el("button", {
      class: "btn ghost", type: "button", text: "Download report",
      title: `Saves ${FILE_NAME}, made in your browser`, onclick: () => download(state),
    });
  }

  window.SS = Object.assign(window.SS || {}, { buildReport: build, reportButton });
})();
