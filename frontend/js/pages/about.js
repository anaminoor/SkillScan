/* About: the sample jobs, how scoring works, the never-invent rule, privacy and the evaluation.
   The evaluation numbers are copied from the README's Key results (docs/evaluation.md has every
   method); update them together. */
(function () {
  const { el, tag, shell, router, countable } = window.SS;

  // README.md, "Ranking (means over 12 labeled resumes)". The last row is the app now.
  const EVAL = [
    ["First run: embeddings only", "0.762", "0.533", "0.827", "0.839"],
    ["First run: skill overlap only", "0.851", "0.633", "0.844", "0.870"],
    ["+ negation, hybrid of both", "0.843", "0.633", "0.894", "0.868"],
    ["SkillScan now: + extended skills list, top 10 re-sorted by score", "0.916", "0.700", "0.902", "0.903", true],
  ];
  const BEST = ["0.916", "0.700", "0.902", "0.903"];
  // Every method measured, on the public repo (opens in a new tab).
  const EVAL_NOTES = "https://github.com/anaminoor/SkillScan/blob/main/docs/evaluation.md";

  function section(id, name, title, body) {
    return el("section", { class: "block about-block", "aria-labelledby": id, "data-reveal": "" },
      [tag(name), el("h2", { id, text: title }), ...body]);
  }
  const p = (text) => el("p", { text });
  const ul = (items) => el("ul", { class: "checks" },
    items.map((t) => (typeof t === "string" ? el("li", { text: t }) : t))); // or a ready <li>

  function evalTable() {
    const head = ["Method", "nDCG@5", "P@5", "R@10", "MRR"];
    // The numbers count up from 0.000 as the table comes into view (motion.js).
    return el("div", { class: "table-wrap", "data-reveal": "" }, [el("table", { class: "eval" }, [
      el("caption", { class: "label", text: "Means over 12 labeled resumes and the 46 sample jobs" }),
      el("thead", {}, [el("tr", {}, head.map((h) => el("th", { scope: "col", text: h })))]),
      el("tbody", {}, EVAL.map(([name, ...rest]) => {
        const now = rest[4] === true;
        return el("tr", { class: now ? "now" : null }, [
          el("th", { scope: "row", text: name }),
          ...rest.slice(0, 4).map((v, i) => el("td", { class: v === BEST[i] ? "best" : null }, [countable(v, 3)])),
        ]);
      })),
    ])]);
  }

  function render(root) {
    root.append(el("section", { class: "page about" }, [
      el("div", { class: "page-head" }, [el("div", {}, [
        tag("ABOUT"),
        el("h1", { text: "How SkillScan works" }),
        el("p", { class: "lede", text: "The jobs, the score, the rewrite checks, your resume's privacy, and how well " +
          "the ranking does." }),
      ])]),

      section("jobs-title", "JOBS", "The jobs are samples", [
        p("SkillScan ranks resumes against 46 sample job postings for fictional companies, written for this " +
          "project. They are not live listings: use the results to see which skills such jobs ask for, not to find openings."),
      ]),

      section("score-title", "SCORING", "How scoring works", [
        p("A scan makes no LLM call. A small local embedding model (all-MiniLM-L6-v2) and the overlap of known " +
          "skills each rank the jobs, and the two rankings are fused to pick 10. \"No experience with React\" is ignored."),
        p("The score is the weighted share of a job's required skills that your resume has:"),
        el("div", { class: "table-wrap" }, [el("table", { class: "weights" }, [
          el("thead", {}, [el("tr", {}, [el("th", { scope: "col", text: "Importance" }), el("th", { scope: "col", text: "Weight" })])]),
          el("tbody", {}, [["high", "3"], ["medium", "2"], ["low", "1"]].map(([k, w]) =>
            el("tr", {}, [el("th", { scope: "row" }, [el("span", { class: `imp ${k}`, text: k })]), el("td", { text: w })]))),
        ])]),
        ul([
          "A skill you have counts in full.",
          "A related skill counts half: PyTorch earns half of Deep Learning, though not the other way round.",
          "A skill your resume only describes as new to you (\"learning Docker\", \"familiar with AWS\") counts half.",
          "Missing skills of high importance are listed as critical gaps.",
        ]),
        el("div", { class: "example panel" }, [
          tag("EXAMPLE"),
          p("A job asks for Python (high, 3), Docker (medium, 2) and Redis (low, 1). A resume with only Python " +
            "covers 3 of 6, so it scores 50."),
        ]),
      ]),

      section("never-title", "NEVER INVENTS", "Suggestions only reword what you wrote", [
        p("\"Tailor my bullets\" asks an LLM to reword your own bullets toward a job. Each suggestion is checked " +
          "in code and rejected if it:"),
        ul([
          "adds a number, a skill, or any new word beyond small connectors and a few equivalent verbs (built / developed);",
          "drops a word that limits the claim, such as \"helped\", \"learning\", \"student project\" or \"not\";",
          "states as done what the original only gives as an aim.",
        ]),
        p("A rejected suggestion is asked for once more, then the original is kept. A bullet whose only change " +
          "would be a verb swap is labelled already relevant. Compare each suggestion with the original before using it."),
      ]),

      section("priv-title", "PRIVACY", "What happens to your resume", [
        ul([
          "It is read in memory on the server, never written to disk and never logged.",
          "Progress messages and errors never contain its text.",
          "The result comes back only to you, and stays in this tab only: not in browser storage, gone on reload.",
          shell.providerNote("li"),
          "The PDF report is built in your browser and sent nowhere. It leaves out your resume's full text.",
        ]),
      ]),

      section("numbers-title", "NUMBERS", "Where the numbers come from", [
        ul([
          "Scan time, 2–8 s: measured on the live site (Render's free plan, a tenth of a CPU) in December 2026.",
          "The evaluation below: computed on the developer's laptop. It depends only on the code, the model, the " +
            "jobs and the labels, so the live site ranks the same way.",
          "Memory use (a 245 MB peak) and laptop timings: measured on the developer's laptop.",
        ]),
      ]),

      section("eval-title", "EVALUATION", "How well the ranking does", [
        p("12 fictional resumes, each labeled against the 46 sample jobs (2 = strong fit, 1 = partial) before " +
          "any results were read."),
        evalTable(),
        ul([
          "nDCG@5: ranking quality of the top 5, graded (a strong fit counts three times a partial one).",
          "P@5: share of the top 5 that fit at all. R@10: share of fitting jobs in the top 10.",
          "MRR: mean of 1 / rank of the first strong fit.",
        ]),
        el("div", { class: "notices" }, [el("div", { class: "notice-item" }, [
          tag("LIMITS"),
          el("span", { class: "msg" }, [
            "Small and synthetic: one resume can move a mean by about 0.08, so treat these as directional. The " +
              "labels were drafted by an AI assistant and reviewed by hand, and partly count listed requirements, " +
              "which favours skill-based methods. The skills list was extended from these same jobs, so the gain " +
              "may be smaller on other postings. ",
            el("a", { href: EVAL_NOTES, target: "_blank", rel: "noopener noreferrer" }, [
              "The project's evaluation notes", el("span", { class: "sr-only", text: " (opens in a new tab)" }),
            ]),
            " list every method measured.",
          ]),
        ])]),
      ]),
    ]));
  }

  router.add("/about", { title: "About", render });
})();
