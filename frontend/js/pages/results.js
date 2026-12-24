/* Results: a summary of the scan and the ranked job cards. Each card opens its Job Detail. */
(function () {
  const { el, tag, ring, countUp, route, store, router, shell, isYours, ranks, roadmap, noticesFor, banner, reportButton } = window.SS;
  const tilt = (card) => window.SS.tilt && window.SS.tilt(card); // motion.js; the cards work without it

  const TOP_GAPS = 3;
  const CARD_GAPS = 3; // missing skills previewed on a card
  const STAGGER_MS = 70; // cards appear in rank order, this far apart (the first dozen; the rest with the 12th)

  function cardDelay(i) { return Math.min(i, 12) * STAGGER_MS; }

  function stat(n, label, cls, count) {
    const num = el("div", { class: "n", text: n });
    if (count) countUp(num, n, 1100, 0);
    return el("div", { class: `stat ${cls || ""}` }, [num, el("div", { class: "label", text: label })]);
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
        stat(best.score, "Best match", "ok", true),
        stat(avg, "Average score", "", true),
        stat(data.resume_skills.length, "Skills found"),
      ]),
      el("p", { class: "best" }, ["Best match: ", el("a", { href: route("job", best.job_id), text: best.title }),
        el("span", { class: "dim", text: ` · ${best.company}` })]),
      el("div", { class: "summary-cols" }, [
        el("div", {}, [
          tag("TOP GAPS", "across these jobs"),
          gaps.length
            ? el("ol", { class: "top-gaps" }, gaps.map((g) => el("li", {}, [
              skillChip(g.skill, `chip bad imp-${g.top}`),
              el("span", { class: "dim", text: ` needed by ${g.jobs.length} of ${scored.length}` }),
            ])))
            : el("p", { class: "dim", text: "No missing skills across these jobs." }),
          gaps.length ? el("a", { class: "more", href: "#/roadmap", text: "Full roadmap →" }) : null,
        ]),
        el("div", {}, [
          tag("YOUR SKILLS"),
          el("div", { class: "skills" }, data.resume_skills.map((s) =>
            skillChip(s, `chip ${learning.has(s.toLowerCase()) ? "warn" : "ok"}`,
              learning.has(s.toLowerCase()) ? "Still learning: counts half" : null))),
        ]),
      ]),
      el("p", { class: "skill-status", role: "status", "aria-live": "polite" }),
    ]);
  }

  /** A skill chip that, hovered or focused, lights the job cards needing the skill (wireChips). */
  function skillChip(skill, cls, title) {
    return el("button", { type: "button", class: `${cls} skill-pick`, "data-skill": skill, "aria-pressed": "false",
      title: title || `Show the jobs that need ${skill}` }, [skill]);
  }

  /** Every skill a job asks for, matched, partial or missing, in lower case. */
  function needs(m) {
    return new Set([...m.matched_skills, ...m.partial_skills.map((p) => p.skill), ...m.missing_skills.map((g) => g.skill)]
      .map((s) => s.toLowerCase()));
  }

  /** Hovering or focusing a chip highlights the cards that need its skill and dims the rest; a click
      (or Enter) pins it, again or Esc clears it. The status line says how many jobs need it. */
  function wireChips(page, matches) {
    const grid = page.querySelector(".job-grid");
    const items = [...grid.children];
    const wanted = matches.map(needs);
    const status = page.querySelector(".skill-status");
    const chips = [...page.querySelectorAll(".skill-pick")];
    let pinned = null;

    function light(skill) {
      grid.classList.toggle("focusing", !!skill);
      const key = skill && skill.toLowerCase();
      let n = 0;
      items.forEach((li, i) => {
        const hit = !!key && wanted[i].has(key);
        li.classList.toggle("needs", hit);
        n += hit;
      });
      status.textContent = skill ? `${skill}: ${n} of ${matches.length} ${matches.length === 1 ? "job needs" : "jobs need"} it` : "";
    }
    function pin(skill) {
      pinned = skill;
      chips.forEach((c) => c.setAttribute("aria-pressed", String(c.dataset.skill === pinned)));
      light(pinned);
    }
    chips.forEach((chip) => {
      const skill = chip.dataset.skill;
      chip.addEventListener("pointerenter", (e) => { if (e.pointerType !== "touch") light(skill); });
      chip.addEventListener("pointerleave", () => light(pinned));
      chip.addEventListener("focus", () => light(skill));
      chip.addEventListener("blur", () => light(pinned));
      chip.addEventListener("click", () => pin(pinned === skill ? null : skill));
    });
    page.addEventListener("keydown", (e) => { if (e.key === "Escape" && pinned) pin(null); });
  }

  function card(m, place, i) {
    const missing = m.missing_skills.slice(0, CARD_GAPS);
    const more = m.missing_skills.length - missing.length;
    const link = el("a", {
      class: "card job-card", href: route("job", m.job_id),
      "aria-label": `${place === null ? "Your job" : `Rank ${place}`}: ${m.title} at ${m.company}, score ${m.score}`,
    }, [
      ring(m.score, false, cardDelay(i)),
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
    ]);
    tilt(link);
    return el("li", { class: "fade-in", style: `animation-delay:${cardDelay(i)}ms` }, [link]);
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
    const page = el("section", { class: "page results" }, [
      el("div", { class: "page-head" }, [
        el("div", {}, [
          tag("RESULTS", `${yours ? "your job + " : ""}${ranked} ${ranked === 1 ? "job" : "jobs"} ranked`),
          el("h1", { text: "Your matches" }),
          el("p", { class: "lede", text: state.how.live === false
            ? `Sample data: a fictional resume ranked against ${ranked} sample job postings (fictional companies).`
            : `The ${ranked} closest of SkillScan's sample job postings (fictional companies, not live listings)` +
              `${yours ? ", plus the job you pasted" : ""}.` }),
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
    ]);
    root.append(page);
    wireChips(page, data.matches);
  }

  router.add("/results", { title: "Results", render });
})();
