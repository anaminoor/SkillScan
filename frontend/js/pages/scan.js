/* Scan: the resume upload, the optional job description, the live log and the live radar. While a
   scan runs its screen is kept, so leaving and coming back shows the same log and radar. A result
   that arrives while you are on another page is kept and announced, not jumped to; a failure is
   announced and its log shown once when you come back.
   A scan is quick (no LLM request), so its real progress events arrive almost at once. The radar
   replays them in order, STEP_MS apart, then holds on the result for HOLD_MS before Results opens:
   never more than MAX_REPLAY_MS after the result arrived. "Skip" or Esc opens Results at once.
   Under reduced motion there is no replay. */
(function () {
  const { el, buildUpload, buildScanRadar, store, router, shell, reducedMotion } = window.SS;

  const STEP_MS = 250;
  const HOLD_MS = 500;
  const MAX_REPLAY_MS = 2000;
  let kept = null; // the screen of a scan that is running, or that failed while you were away
  let skipNow = null; // skips the replay on screen, if one is playing

  /** Runs queued radar updates in order, at least STEP_MS apart; then() runs once the queue is empty. */
  function makeReplay() {
    let queue = [];
    let timer = null;
    let last = -Infinity;
    let after = null;
    function settle() {
      if (after && !queue.length && !timer) {
        const fn = after;
        after = null;
        fn();
      }
    }
    function next() {
      timer = null;
      const fn = queue.shift();
      if (fn) {
        fn();
        last = performance.now();
      }
      if (queue.length) timer = setTimeout(next, STEP_MS);
      settle();
    }
    return {
      push(fn) {
        if (reducedMotion()) {
          fn();
          return;
        }
        queue.push(fn);
        if (!timer) timer = setTimeout(next, Math.max(0, last + STEP_MS - performance.now()));
      },
      flush() {
        clearTimeout(timer);
        timer = null;
        while (queue.length) queue.shift()();
        settle();
      },
      then(fn) {
        after = fn;
        settle();
      },
      reset() {
        clearTimeout(timer);
        timer = null;
        queue = [];
        after = null;
        last = -Infinity;
      },
    };
  }

  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape" && skipNow && router.current() === "/scan") skipNow();
  });

  function fresh() {
    const main = el("div", { class: "upload scan-main" });
    const radar = buildScanRadar();
    const node = el("section", { class: "page scan", "aria-labelledby": "up-title" }, [main, radar.node]);
    const session = { node, running: false, done: false };
    const replay = makeReplay();
    const skip = el("button", { class: "btn ghost skip-replay hidden", type: "button", text: "Skip ›",
      "aria-label": "Skip the radar replay and open the results" });
    radar.node.append(skip);
    let ceiling = null;
    let hold = null;
    let skipped = false; // once skipped, the result opens the moment it is in

    function stopReplay() {
      clearTimeout(ceiling);
      clearTimeout(hold);
      skip.classList.add("hidden");
      skipNow = null;
    }
    function openResults() {
      stopReplay();
      if (router.current() === "/scan" && node.isConnected) router.go("#/results");
    }
    function skipReplay() {
      skipped = true;
      replay.flush(); // shows every real event that has arrived, at once
      if (session.done) openResults();
    }
    skip.addEventListener("click", skipReplay);

    buildUpload(main, (data, how) => {
      session.done = true;
      store.set(data, how);
      if (router.current() !== "/scan") {
        stopReplay();
        replay.flush();
        shell.toast(how.live ? "Scan finished." : "Sample loaded.", { href: "#/results", text: "View results" });
        return;
      }
      if (reducedMotion()) {
        router.go("#/results");
        return;
      }
      if (skipped) {
        openResults();
        return;
      }
      replay.then(() => { hold = setTimeout(openResults, HOLD_MS); });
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
      started(how) {
        stopReplay();
        replay.reset();
        skipped = false;
        radar.start(how);
        if (!reducedMotion()) {
          skip.classList.remove("hidden");
          skipNow = skipReplay;
        }
      },
      step(data) { replay.push(() => radar.step(data)); },
      finished(result, how) {
        replay.push(() => radar.result(result, how));
        ceiling = setTimeout(() => {
          replay.flush();
          if (session.done) openResults();
        }, MAX_REPLAY_MS);
      },
      failed(error) {
        replay.flush();
        stopReplay();
        radar.fail(error);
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
