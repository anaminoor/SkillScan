/* Scan (#/scan): the upload form and live log. The form outlives the page, so a scan keeps running
   (and its log keeps filling) if you look at another page meanwhile; a toast says when it is done. */
(function () {
  const { el, buildUpload, store, router, toast, setBusy } = window.SS;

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

  function build() {
    root = el("section", { class: "scan-page" });
    const form = el("div", { class: "upload scan-console panel hud", "aria-labelledby": "up-title" });
    buildUpload(form, onDone, {
      busy(now) {
        running = now;
        setBusy(now);
        form.classList.toggle("running", now); // the scanning beam
      },
    });
    root.append(form);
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
