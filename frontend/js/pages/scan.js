/* Scan: the resume upload, the optional job description, the live log and the live radar. While a
   scan runs its screen is kept, so leaving and coming back shows the same log and radar. A result
   that arrives while you are on another page is kept and announced, not jumped to; a failure is
   announced and its log shown once when you come back. On the page, a result is shown on the radar
   for HOLD_MS (or until "View results") before Results opens. */
(function () {
  const { el, buildUpload, buildScanRadar, store, router, shell, reducedMotion } = window.SS;

  const HOLD_MS = 1800;
  let kept = null; // the screen of a scan that is running, or that failed while you were away

  function fresh() {
    const main = el("div", { class: "upload scan-main" });
    const radar = buildScanRadar();
    const node = el("section", { class: "page scan", "aria-labelledby": "up-title" }, [main, radar.node]);
    const session = { node, running: false, done: false };
    buildUpload(main, (data, how) => {
      session.done = true;
      store.set(data, how);
      if (router.current() !== "/scan") {
        shell.toast(how.live ? "Scan finished." : "Sample loaded.", { href: "#/results", text: "View results" });
        return;
      }
      if (reducedMotion()) {
        router.go("#/results");
        return;
      }
      setTimeout(() => {
        if (router.current() === "/scan" && node.isConnected) router.go("#/results");
      }, HOLD_MS);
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
      started: radar.start,
      finished: radar.result,
      step: radar.step,
      failed: radar.fail,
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
