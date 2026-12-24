/* About: how scoring works, the never-invent rule, privacy and the evaluation results.
   The evaluation numbers are copied from the README's Evaluation section; update both together. */
(function () {
  const { el, tag, shell, router, countable } = window.SS;

  // README.md, "Results (means over 12 resumes)". best: the column's best value, shown bold.
  const EVAL = [
    ["Baseline: embeddings", "0.762", "0.533", "0.827", "0.839"],
    ["Baseline: keywords (taxonomy skill overlap)", "0.851", "0.633", "0.844", "0.870"],
    ["+ negation: embeddings", "0.786", "0.567", "0.827", "0.840"],
    ["+ negation: keywords", "0.851", "0.633", "0.844", "0.863"],
    ["Hybrid: reciprocal rank fusion of both", "0.843", "0.633", "0.894", "0.868"],
    ["Embeddings top 10, re-sorted by skill score", "0.843", "0.650", "0.827", "0.826"],
    ["Hybrid top 10, re-sorted by skill score (the app before)", "0.870", "0.683", "0.894", "0.829"],
    ["+ taxonomy from the jobs' stored skills: keywords", "0.900", "0.683", "0.844", "0.882"],
    ["+ taxonomy: hybrid", "0.855", "0.650", "0.902", "0.873"],
    ["+ taxonomy: hybrid top 10, re-sorted by skill score (the app now)", "0.916", "0.700", "0.902", "0.903", true],
  ];
  const BEST = ["0.916", "0.700", "0.902", "0.903"];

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
      el("caption", { class: "label", text: "Means over 12 labeled resumes and 46 jobs" }),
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
        el("p", { class: "lede", text: "What the score means, why suggestions never invent anything, what happens " +
          "to your resume, and how well the ranking does on labeled data." }),
      ])]),

      section("score-title", "SCORING", "How scoring works", [
        p("Retrieval picks the 10 jobs to analyse. It fuses two rankings, embedding similarity and the overlap of " +
          "known skills, and is never shown as a score. Phrases such as \"no experience with React\" are ignored."),
        p("The score is the weighted share of a job's required skills that your resume has. It needs no AI call."),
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
        p("The AI is asked to reword your own bullets toward a job. Every suggestion is then checked in code, " +
          "and rejected if it:"),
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
          "The PDF report is built in your browser and downloaded straight to you: nothing is sent to the server for it. It leaves out your resume's full text.",
        ]),
      ]),

      section("numbers-title", "NUMBERS", "Where the numbers come from", [
        ul([
          "Scan time, 2–8 s (Home): measured on the live site, on Render's free plan with a tenth of a CPU, in " +
            "December 2026: about 2 s for a short resume and 7 s for a two-page one. The first visit after 15 quiet " +
            "minutes adds about a minute while the server wakes.",
          "The evaluation below: computed offline on the developer's laptop. It depends only on the code, the model, " +
            "the 46 jobs and the labels, so the live site ranks the same way.",
          "Memory use and laptop timings in the README (scans under a second, a 245 MB peak): measured on the " +
            "developer's laptop, not on the live server.",
        ]),
      ]),

      section("eval-title", "EVALUATION", "How well the ranking does", [
        p("Offline, on 12 fictional resumes labeled against the 46 jobs (2 = strong fit, 1 = partial). " +
          "The labels were frozen before any results were read."),
        evalTable(),
        ul([
          "nDCG@5: ranking quality of the top 5, graded (a strong fit counts three times a partial one).",
          "P@5: share of the top 5 that fit at all. R@10: share of fitting jobs in the top 10.",
          "MRR: mean of 1 / rank of the first strong fit.",
        ]),
        el("div", { class: "notices" }, [el("div", { class: "notice-item" }, [
          tag("LIMITS"),
          el("span", { class: "msg", text: "Small and synthetic: one resume can move a mean by about 0.08, so treat " +
            "these as directional. The labels were drafted by an AI assistant and reviewed by hand, and partly count " +
            "listed requirements, which favours skill-based methods. The skills list was extended from the " +
            "same 46 jobs the eval ranks, so its gain may be smaller on other job data." }),
        ])]),
      ]),
    ]));
  }

  router.add("/about", { title: "About", render });
})();
