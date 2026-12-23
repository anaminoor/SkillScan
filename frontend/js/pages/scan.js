/* Scan: the resume upload, the optional job description and the live log. While a scan runs its
   screen is kept, so leaving and coming back shows the same log. A result that arrives while you
   are on another page is kept and announced, not jumped to; a failure is announced and its log
   shown once when you come back. */
(function () {
  const { el, buildUpload, store, router, shell } = window.SS;

  let kept = null; // the screen of a scan that is running, or that failed while you were away

  function fresh() {
    const node = el("section", { class: "page upload", "aria-labelledby": "up-title" });
    const session = { node, running: false, done: false };
    buildUpload(node, (data, how) => {
      session.done = true;
      store.set(data, how);
      if (router.current() === "/scan") router.go("#/results");
      else shell.toast(how.live ? "Scan finished." : "Sample loaded.", { href: "#/results", text: "View results" });
    }, {
      running(on) {
        session.running = on;
        if (on) {
          session.done = false;
          kept = session;
        } else if (session.done) {
          if (kept === session) kept = null;
        } else if (router.current() !== "/scan") {
          shell.toast("The scan stopped with an error.", { href: "#/scan", text: "See why" });
        }
      },
    });
    return node;
  }

  function render(root) {
    if (!kept) {
      root.append(fresh());
      return;
    }
    const { node, running } = kept;
    if (!running) kept = null; // a failed scan's log is shown once
    root.append(node);
  }

  router.add("/scan", { title: "Scan", render });
})();
