/* Scan (#/scan): the upload form and live log. The form outlives the page, so a scan keeps running
   (and its log keeps filling) if you look at another page meanwhile; a toast says when it is done. */
(function () {
  const { el, buildUpload, store, router, toast, setBusy, label } = window.SS;

  let root = null;
  let running = false;
  let finished = false; // the last scan delivered its result: the next visit starts fresh

  function onDone(result, how) {
    finished = true;
    running = false;
    setBusy(false);
    store.setResult(result, how);
    if (router.path() === "/scan") {
      router.navigate("#/results");
    } else {
      const n = result.matches.length;
      toast(`Scan finished: ${n} ${n === 1 ? "job" : "jobs"} ranked.`, { href: "#/results", link: "View results" });
    }
  }

  /** Beside the console: the files it reads, tips for a better scan, and what happens during one. */
  function aside() {
    const files = el("div", { class: "files", "aria-hidden": "true" }, ["pdf", "docx", "txt"].map((t) =>
      el("div", { class: `file-ico ${t} pop-once` }, [el("span", { text: t.toUpperCase() })])));
    const tips = [
      "Upload a PDF with real text, or the DOCX. A scanned PDF is a picture: there is no text to read.",
      "Name your skills plainly, in a Skills section: Python, SQL, Docker.",
      "Learning something? Say so (\"learning Docker\"): it counts half.",
      "Have one job in mind? Paste its description: it is scored first.",
    ];
    const steps = [
      ["Upload", "Your file goes to the server, into memory only."],
      ["Read", "Its text is read: PDF, DOCX or plain text."],
      ["Extract skills", "The AI lists the skills your resume shows."],
      ["Retrieve", "Embeddings find the 10 postings closest to your resume."],
      ["Score and reword", "Each job is scored by its skills; your bullets are reworded and checked."],
      ["Results", "They open here. Nothing is kept on the server."],
    ];
    return el("aside", { class: "scan-aside", "aria-label": "About scanning" }, [
      el("section", { class: "aside-card panel" }, [
        label("FILES"), el("h2", { text: "PDF, DOCX or plain text" }), files,
        el("p", { class: "sub", text: "Up to 5 MB, read in memory and never stored." }),
      ]),
      el("section", { class: "aside-card panel" }, [
        label("TIPS"), el("h2", { text: "For a better scan" }),
        el("ul", { class: "ticks" }, tips.map((t) => el("li", { text: t }))),
      ]),
      el("section", { class: "aside-card panel" }, [
        label("WHAT HAPPENS"), el("h2", { text: "About half a minute, step by step" }),
        el("ol", { class: "timeline" }, steps.map(([t, d]) => el("li", {}, [el("b", { text: t }), d]))),
      ]),
    ]);
  }

  function build() {
    root = el("section", { class: "scan-page scan-layout" });
    const form = el("div", { class: "upload scan-console panel hud", "aria-labelledby": "up-title" });
    buildUpload(form, onDone, {
      busy(now) {
        running = now;
        setBusy(now);
        form.classList.toggle("running", now); // the scanning beam
      },
    });
    root.append(form, aside());
    finished = false;
  }

  const page = {
    title: "Scan",
    nav: "scan",
    render() {
      if (!root || finished) build();
      return root;
    },
  };

  window.SS = Object.assign(window.SS || {}, {
    scanPage: Object.assign(page, {
      /** A fresh form, unless a scan is running. */
      fresh() { if (!running) root = null; },
    }),
  });
})();
