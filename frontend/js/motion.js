/* Small motions (DESIGN.md, Motion): the scan line that sweeps down on each page change, the tilt
   and glow of job cards under a mouse or pen, and appear-on-scroll: sections that rise into view,
   [ LABELS ] that decode, numbers that count up, the How it works rail and the hero grid's drift.

   Nothing is hidden unless this script is running: it adds html.motion-on, and only that class
   hides content waiting for its entrance. Under prefers-reduced-motion it never adds it, so every-
   thing shows in its final state. Hidden content stays in the accessibility tree, and focusing it
   shows it at once. */
(function () {
  const { el, reducedMotion, router } = window.SS;

  const MAX_TILT = 4; // degrees
  const FINE = window.matchMedia("(hover: hover) and (pointer: fine)");
  const REDUCE = window.matchMedia("(prefers-reduced-motion: reduce)");
  const html = document.documentElement;

  /** Tilt `card` toward the pointer, with a glow under it. */
  function tilt(card) {
    card.classList.add("tilt");
    let frame = 0;
    card.addEventListener("pointermove", (e) => {
      if (!FINE.matches || reducedMotion() || e.pointerType === "touch") return;
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const box = card.getBoundingClientRect();
        const x = (e.clientX - box.left) / box.width; // 0..1
        const y = (e.clientY - box.top) / box.height;
        card.style.setProperty("--rx", `${((0.5 - y) * 2 * MAX_TILT).toFixed(2)}deg`);
        card.style.setProperty("--ry", `${((x - 0.5) * 2 * MAX_TILT).toFixed(2)}deg`);
        card.style.setProperty("--mx", `${(x * 100).toFixed(1)}%`);
        card.style.setProperty("--my", `${(y * 100).toFixed(1)}%`);
        card.classList.add("tilting");
      });
    });
    card.addEventListener("pointerleave", () => {
      cancelAnimationFrame(frame);
      card.classList.remove("tilting");
      card.style.removeProperty("--rx");
      card.style.removeProperty("--ry");
    });
  }

  /** A thin line sweeping down the screen as a new page comes in (not on the first page). */
  let first = true;
  router.onChange(() => {
    if (first) { first = false; return; }
    if (reducedMotion()) return;
    document.querySelectorAll(".scanline").forEach((n) => n.remove());
    const line = el("div", { class: "scanline", "aria-hidden": "true" });
    line.addEventListener("animationend", () => line.remove());
    document.body.append(line);
  });

  /* ---------- numbers that count up (made by SS.countable in dom.js) ---------- */

  const COUNT_MS = 600;
  const format = (v, decimals) => v.toFixed(decimals);

  function countPrepare(node) {
    node.querySelector(".count-shown").textContent = format(0, Number(node.dataset.decimals));
  }

  function countRun(node, delay) {
    const to = Number(node.dataset.count), decimals = Number(node.dataset.decimals);
    const shown = node.querySelector(".count-shown");
    setTimeout(() => {
      const t0 = performance.now();
      const tick = (t) => {
        const p = Math.min(1, (t - t0) / COUNT_MS);
        shown.textContent = format(to * (1 - Math.pow(1 - p, 3)), decimals);
        if (p < 1) requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    }, delay || 0);
  }

  function countFinish(node) {
    node.querySelector(".count-shown").textContent = format(Number(node.dataset.count), Number(node.dataset.decimals));
  }

  /* ---------- [ LABELS ] decode ---------- */

  const DECODE_MS = 360;
  const GLYPHS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789#%&*+<>/=";
  // The bracketed word of section-level labels only: not in cards, bullets, buttons or the log.
  const LABELS = [
    ".page :is(section, .block, .panel, .skill-list, .summary-cols > div, .page-head > div, .job-title) > .label > b",
    ".page h2.label > b",
  ].join(", ");
  const NO_DECODE = ".job-card, .feature, .road-row, .bullet, button, .log, [role=alert], .notices, .tailor-error";

  function decode(b) {
    const final = b.textContent;
    if (!final.trim()) return;
    const shown = el("span", { "aria-hidden": "true" });
    b.replaceChildren(el("span", { class: "sr-only", text: final }), shown);
    const scramble = (elapsed) => [...final].map((ch, i) =>
      (ch === " " || elapsed >= 80 + (i / final.length) * (DECODE_MS - 120)) ? ch : GLYPHS[(Math.random() * GLYPHS.length) | 0]
    ).join("");
    const t0 = performance.now();
    let last = -Infinity;
    shown.textContent = scramble(0);
    const tick = (t) => {
      const elapsed = t - t0;
      if (elapsed >= DECODE_MS || !b.isConnected) {
        b.textContent = final; // one plain text node again
        return;
      }
      if (t - last >= 40) { // a terminal-like flicker, not every frame
        last = t;
        shown.textContent = scramble(elapsed);
      }
      requestAnimationFrame(tick);
    };
    requestAnimationFrame(tick);
  }

  /* ---------- appear on scroll ---------- */

  const STAGGER_MS = 70;
  const MAX_STAGGER = 6; // the 7th card and later, appearing together, wait no longer than the 6th
  const ITEMS = "[data-reveal-group] > *";
  const TARGETS = `[data-reveal], ${ITEMS}`;
  const seen = new WeakSet();
  let observer = null;

  const motionOn = () => !REDUCE.matches && "IntersectionObserver" in window;

  function show(target, delay) {
    if (target.classList.contains("revealed")) return;
    target.style.setProperty("--reveal-delay", `${delay}ms`);
    target.classList.add("revealed");
    target.addEventListener("animationend", function done(e) {
      if (e.target !== target) return;
      target.classList.add("reveal-done");
      target.removeEventListener("animationend", done);
    });
  }

  function onSeen(entries) {
    const visible = entries.filter((e) => e.isIntersecting).map((e) => e.target)
      .sort((a, b) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1));
    const inGroup = new Map(); // group element -> how many of its cards appear in this batch so far
    for (const target of visible) {
      observer.unobserve(target);
      const kind = target.dataset.motion;
      if (kind === "label") setTimeout(() => decode(target), 100); // as its section starts to rise
      else if (kind === "count") countRun(target, 120);
      else {
        let delay = 0;
        if (target.parentElement && target.parentElement.hasAttribute("data-reveal-group")) {
          const k = inGroup.get(target.parentElement) || 0;
          inGroup.set(target.parentElement, k + 1);
          delay = Math.min(k, MAX_STAGGER) * STAGGER_MS;
        }
        show(target, delay);
      }
    }
  }

  function watch(node, kind) {
    if (seen.has(node)) return;
    seen.add(node);
    node.dataset.motion = kind;
    if (kind === "count") countPrepare(node);
    observer.observe(node);
  }

  /** Watch every entrance under `root` that is not watched yet. */
  function scan(root) {
    if (!observer || !root.querySelectorAll) return;
    const all = (sel) => [...(root.matches && root.matches(sel) ? [root] : []), ...root.querySelectorAll(sel)];
    all(TARGETS).forEach((n) => watch(n, "reveal"));
    all(LABELS).forEach((b) => { if (!b.closest(NO_DECODE)) watch(b, "label"); });
    all("[data-count]").forEach((n) => watch(n, "count"));
  }

  /** Show everything at once, final state: reduced motion switched on, or a script error. */
  function finishAll() {
    html.classList.remove("motion-on");
    if (observer) observer.disconnect();
    observer = null;
    document.querySelectorAll("[data-count]").forEach(countFinish);
    document.querySelectorAll(".steps-wrap").forEach((w) => w._steps && w._steps.complete());
  }

  function startReveals() {
    if (!motionOn()) return;
    observer = new IntersectionObserver(onSeen, { rootMargin: "0px 0px -12% 0px", threshold: 0 });
    html.classList.add("motion-on");
    const view = document.getElementById("view");
    new MutationObserver((records) => {
      for (const r of records) r.addedNodes.forEach((n) => { if (n.nodeType === 1) scan(n); });
    }).observe(view, { childList: true, subtree: true });
    scan(view);
    // Focus never lands on something invisible: a focused element appears at once.
    document.addEventListener("focusin", (e) => {
      const target = e.target.closest && e.target.closest(TARGETS);
      if (target && !target.classList.contains("revealed")) {
        if (observer) observer.unobserve(target);
        show(target, 0);
      }
    });
    REDUCE.addEventListener("change", () => { if (REDUCE.matches) finishAll(); });
    window.addEventListener("error", finishAll);
  }

  /* ---------- How it works: the rail between the steps ---------- */

  /** Draw the rail of a .steps-wrap as the page scrolls; light each step as the rail reaches it.
      It only grows. Under reduced motion it is drawn in full at once. */
  function stepsRail(wrap) {
    const rail = wrap.querySelector(".steps-rail");
    const fill = rail.querySelector(".fill");
    const nodes = [...rail.querySelectorAll(".node")];
    const steps = [...wrap.querySelectorAll(".how-step")];
    let row = true, at = [], progress = 0, frame = 0, near = false;

    function layout() {
      const box = wrap.getBoundingClientRect();
      const centers = steps.map((s) => {
        const n = s.querySelector(".step-n").getBoundingClientRect();
        return { x: n.left + n.width / 2 - box.left, y: n.top + n.height / 2 - box.top };
      });
      row = centers.length > 1 && Math.abs(centers[1].y - centers[0].y) < 4;
      wrap.classList.toggle("row", row);
      wrap.classList.toggle("col", !row);
      const a = row ? "x" : "y";
      const start = centers[0][a], end = centers[centers.length - 1][a], span = Math.max(1, end - start);
      rail.style.cssText = row ? `left:${start}px;width:${span}px` : `top:${start}px;height:${span}px`;
      at = centers.map((c) => (c[a] - start) / span);
      nodes.forEach((n, i) => n.style.setProperty("--at", `${(at[i] * 100).toFixed(2)}%`));
      draw();
    }

    function measure() {
      const vh = window.innerHeight;
      const r = rail.getBoundingClientRect();
      const anchor = vh * 0.7; // the rail draws as it passes 70% down the screen
      const p = row ? (anchor - r.top) / (vh * 0.4) : (anchor - r.top) / Math.max(1, r.height);
      progress = Math.max(progress, Math.min(1, Math.max(0, p)));
    }

    function draw() {
      fill.style.transform = row ? `scaleX(${progress})` : `scaleY(${progress})`;
      steps.forEach((s, i) => s.classList.toggle("lit", progress > 0 && progress >= at[i] - 0.001));
      nodes.forEach((n, i) => n.classList.toggle("lit", progress > 0 && progress >= at[i] - 0.001));
    }

    function onScroll() {
      if (!near || frame || progress >= 1) return;
      frame = requestAnimationFrame(() => { frame = 0; measure(); draw(); });
    }

    const api = { complete() { progress = 1; draw(); } };
    wrap._steps = api;
    if ("ResizeObserver" in window) new ResizeObserver(layout).observe(wrap);
    layout();
    wrap.classList.add("ready");
    if (!motionOn()) { api.complete(); return; }
    new IntersectionObserver(([e]) => { near = e.isIntersecting; onScroll(); }, { rootMargin: "200px 0px" }).observe(wrap);
    window.addEventListener("scroll", onScroll, { passive: true });
    window.addEventListener("resize", onScroll, { passive: true });
    measure();
    draw();
  }

  /* ---------- Home hero: the grid drifts with the mouse ---------- */

  const DRIFT_PX = 10;
  function heroDrift(hero) {
    const layer = hero.querySelector(".hero-grid");
    if (!layer) return;
    let frame = 0;
    hero.addEventListener("pointermove", (e) => {
      if (!FINE.matches || REDUCE.matches || e.pointerType === "touch") return;
      cancelAnimationFrame(frame);
      frame = requestAnimationFrame(() => {
        const box = hero.getBoundingClientRect();
        const x = ((e.clientX - box.left) / box.width - 0.5) * 2; // -1..1
        const y = ((e.clientY - box.top) / box.height - 0.5) * 2;
        layer.style.transform = `translate3d(${(-x * DRIFT_PX).toFixed(1)}px, ${(-y * DRIFT_PX).toFixed(1)}px, 0)`;
      });
    });
    hero.addEventListener("pointerleave", () => {
      cancelAnimationFrame(frame);
      layer.style.transform = "";
    });
  }

  // Page parts with behaviour of their own, set up as each page renders.
  router.onChange(() => {
    const view = document.getElementById("view");
    view.querySelectorAll(".steps-wrap").forEach(stepsRail);
    view.querySelectorAll(".hero").forEach(heroDrift);
  });

  window.SS = Object.assign(window.SS || {}, { tilt });
  startReveals();
})();
