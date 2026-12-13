/* About (#/about): how scoring works, the never-invent rule, privacy, the stack, evaluation. */
(function () {
  const { el, label, pageHead, sectionHead, getStatus, icon } = window.SS;

  // A worked example of the score, as backend/analyzer.py computes it.
  const EXAMPLE = [
    { skill: "Python", imp: "high", w: 3, got: "have it", pts: 3 },
    { skill: "Docker", imp: "high", w: 3, got: "missing", pts: 0 },
    { skill: "SQL", imp: "medium", w: 2, got: "learning: half", pts: 1 },
    { skill: "PostgreSQL", imp: "medium", w: 2, got: "has MySQL: half", pts: 1 },
    { skill: "Git", imp: "low", w: 1, got: "have it", pts: 1 },
  ];

  function scoring() {
    const total = EXAMPLE.reduce((s, r) => s + r.w, 0);
    const got = EXAMPLE.reduce((s, r) => s + r.pts, 0);
    const score = Math.floor((200 * got + total) / (2 * total)); // rounds .5 up, as the backend does
    return el("section", { class: "section about-sec", "aria-labelledby": "score-title" }, [
      sectionHead(1, "SCORING", "How scoring works", null, "score-title"),
      el("div", { class: "about-grid" }, [
        el("div", { class: "prose" }, [
          el("p", { text: "Every job lists the skills it asks for, each with an importance. The score is the share of that weight your resume covers:" }),
          el("ul", { class: "weights" }, [
            el("li", {}, [el("span", { class: "imp high", text: "high" }), el("b", { text: "3" })]),
            el("li", {}, [el("span", { class: "imp medium", text: "medium" }), el("b", { text: "2" })]),
            el("li", {}, [el("span", { class: "imp low", text: "low" }), el("b", { text: "1" })]),
          ]),
          el("p", {}, [el("b", { text: "Half credit. " }),
            "A skill counts half when your resume has a related one (MySQL for PostgreSQL), or says you are still learning it or know only the basics."]),
          el("p", {}, [el("b", { text: "Similarity only picks candidates. " }),
            "Embeddings find the 10 postings closest to your resume. After that, only skills decide the score: a job does not rank higher for sounding like your resume."]),
          el("p", {}, [el("b", { text: "Gaps " }), "are the skills a job asks for that your resume does not show, most important first. High-importance gaps are its critical gaps."]),
        ]),
        el("figure", { class: "calc panel hud" }, [
          label("WORKED EXAMPLE"),
          el("table", {}, [
            el("thead", {}, [el("tr", {}, ["Skill", "Importance", "Weight", "Your resume", "Points"].map((h, i) => el("th", { scope: "col", class: i === 1 ? "imp-col" : null, text: h })))]),
            el("tbody", {}, EXAMPLE.map((r) => el("tr", {}, [
              el("td", { text: r.skill }),
              el("td", { class: "imp-col" }, [el("span", { class: `imp ${r.imp}`, text: r.imp })]),
              el("td", { class: "num", text: String(r.w) }),
              el("td", { class: r.pts === r.w ? "ok" : r.pts ? "warn" : "bad", text: r.got }),
              el("td", { class: "num", text: String(r.pts) }),
            ]))),
            el("tfoot", {}, [el("tr", {}, [
              el("td", { text: "Total" }), el("td", { class: "imp-col" }), el("td", { class: "num", text: String(total) }),
              el("td", { text: `${got} / ${total} × 100` }), el("td", { class: "num score", "data-count": String(score), text: String(score) }),
            ])]),
          ]),
          el("figcaption", { class: "sub", text: "Halves round up: 6 of 11 is 54.5, scored 55." }),
        ]),
      ]),
    ]);
  }

  /** From file to report: the six stages, as a diagram whose nodes appear in turn. */
  function pipeline() {
    const stages = [
      ["doc", "READ", "Your PDF, DOCX or text is read in server memory."],
      ["search", "EXTRACT", "The fast AI model lists the skills your resume shows."],
      ["radar", "RETRIEVE", "Embeddings find the 10 postings closest to your resume."],
      ["gauge", "SCORE", "Each job's skills are weighed: high 3, medium 2, low 1."],
      ["pen", "REWRITE", "The main AI model rewords your bullets toward each job."],
      ["shield", "CHECK", "Every rewrite is checked; any that invents is dropped."],
    ];
    return el("section", { class: "section about-sec", "aria-labelledby": "pipe-title" }, [
      sectionHead(2, "PIPELINE", "From file to report", "What happens in the half minute between upload and results.", "pipe-title"),
      el("ol", { class: "pipeline", "data-stagger": "110" }, stages.map(([ico, t, d], i) => el("li", { class: "pipe-node panel" }, [
        el("span", { class: "ico-box" }, [icon(ico)]),
        el("span", { class: "step", text: String(i + 1).padStart(2, "0") }),
        el("h3", { text: t }),
        el("p", { text: d }),
      ]))),
    ]);
  }

  function neverInvent() {
    const checks = [
      ["No new numbers", "A rewrite may not add a figure, percentage or count your bullet does not have."],
      ["No new skills", "Only tools the bullet names, or the heading of its own project or job names."],
      ["No new words", "Beyond your bullet's own words, only connectors and plain synonyms of its verbs."],
      ["You did the work", "A rewrite may not start with a tool, as if PyTorch built the classifier."],
    ];
    return el("section", { class: "section about-sec", "aria-labelledby": "invent-title" }, [
      sectionHead(3, "BULLETS", "The never-invent rule", "Suggested bullets only rephrase what your resume already says. The AI is asked to, and the code checks every rewrite before you see it.", "invent-title"),
      el("ul", { class: "rule-cards" }, checks.map(([t, d]) => el("li", { class: "panel" }, [el("h3", { text: t }), el("p", { text: d })]))),
      el("p", { class: "prose-note" }, [
        "A rewrite that fails a check is dropped, and the bullet is shown ",
        el("b", { class: "kept", text: "[ KEPT AS WRITTEN ]" }),
        ". One that would only swap a word for its synonym is shown ",
        el("b", { class: "relevant", text: "[ ALREADY RELEVANT ]" }),
        ". Only real rewordings are labelled ",
        el("b", { class: "reworded", text: "[ REWORDED ]" }), ".",
      ]),
    ]);
  }

  function privacy() {
    return el("section", { class: "section about-sec", "aria-labelledby": "priv-title" }, [
      sectionHead(4, "PRIVACY", "Your resume is processed in memory, never stored", null, "priv-title"),
      el("ul", { class: "checks" }, [
        "The server reads your file in memory for one analysis. It never writes it to disk, logs it, or puts it in an error message.",
        "The result comes back to you alone. In your browser it lives in this tab's memory: not in cookies, local storage or the URL. A reload forgets it.",
        "To read your skills and reword your bullets, the text goes to the configured AI provider through its API, under that provider's terms.",
        "The job index holds public job postings only. The status and jobs endpoints carry no resume data and no keys.",
      ].map((t) => el("li", { text: t }))),
    ]);
  }

  function stack() {
    const models = el("span", { text: "loading…" });
    getStatus().then((s) => {
      const m = s.models || {};
      const parts = [];
      if (m.main) parts.push(`${m.main} for rewrites`);
      if (m.fast) parts.push(`${m.fast} for skill extraction`);
      models.textContent = s.provider === "mock" ? "mock provider (sample answers, no key)" : `${s.provider}: ${parts.join(", ") || "default models"}`;
    }).catch(() => { models.textContent = "unknown (backend offline)"; });
    const rows = [
      ["Backend", "Python, FastAPI, server-sent events for the live log"],
      ["Parsing", "PDF, DOCX and plain text, read in memory"],
      ["Retrieval", "sentence-transformers embeddings (all-MiniLM-L6-v2) in a ChromaDB vector store"],
      ["AI", "Gemini or Claude behind one call, llm.generate_json(); every answer validated with pydantic"],
      ["Now running", models],
      ["Frontend", "Vanilla JavaScript, a small hash router, no framework and no build step; Chart.js for the radar"],
    ];
    return el("section", { class: "section about-sec", "aria-labelledby": "stack-title" }, [
      sectionHead(5, "STACK", "What it runs on", null, "stack-title"),
      el("dl", { class: "stack panel" }, rows.flatMap(([k, v]) => [el("dt", { class: "label", text: k }), el("dd", {}, [v])])),
    ]);
  }

  function evaluation() {
    return el("section", { class: "section about-sec", "aria-labelledby": "eval-title" }, [
      sectionHead(6, "EVALUATION", "How well the ranking agrees with people", null, "eval-title"),
      el("div", { class: "eval-slot" }, [
        el("span", { class: "label" }, ["[ ", el("b", { class: "pending", text: "PENDING" }), " ]"]),
        el("p", { text: "Results will appear here: how often the retriever ranks jobs the way a person would, measured on 10 to 15 labelled resume and job pairs (the eval/ folder)." }),
      ]),
    ]);
  }

  const page = {
    title: "About",
    nav: "about",
    render() {
      return el("div", { class: "about-page" }, [
        pageHead("ABOUT", "How SkillScan works",
          "What the score means, what the AI may and may not write, and what happens to your resume."),
        scoring(), pipeline(), neverInvent(), privacy(), stack(), evaluation(),
      ]);
    },
  };

  window.SS = Object.assign(window.SS || {}, { aboutPage: page });
})();
