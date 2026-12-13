/* Motion (DESIGN.md "Motion"): reveal on scroll with a stagger, count-ups, ring fills, the cursor
   spotlight on cards, and a typed terminal line. With reduced motion, or without
   IntersectionObserver, none of it runs: everything is shown at once, with its final values. */
(function () {
  const { reducedMotion } = window.SS;
  const html = document.documentElement;
  const CAN = "IntersectionObserver" in window;
  // Pictures follow the scroll in CSS where scroll-driven animations exist; elsewhere they pop once.
  const SCROLL_LINKED = window.CSS && CSS.supports && CSS.supports("animation-timeline: view()");
  const STAGGER_MS = 60;
  const MAX_STEPS = 8;
  const COUNT_MS = 900;

  function on() { return CAN && !reducedMotion(); }
  function sync() { html.classList.toggle("motion", on()); }
  sync();
  window.matchMedia("(prefers-reduced-motion: reduce)").addEventListener("change", sync);

  // Items of these groups appear one after another; these single blocks appear on their own.
  const GROUPS = [
    ".summary > *", ".job-cards > li", ".gap-cards > li", ".features > *", ".steps > li",
    ".jobs-grid > li", ".rule-cards > li", ".stats > *", ".stats-band > *", ".bullet-list > *",
    ".group .items > *", ".checks > li", ".calc tbody tr", ".who-cards > li", ".faq-list > *",
    ".scan-aside > *", ".insights > *", ".pipeline > li", ".next-cards > *",
  ];
  const SINGLES = [
    ".section-head", ".privacy", ".score-panel", ".radar-panel", ".skills-panel", ".have", ".gaps-bar",
    ".toolbar", ".jobs-bar", ".diff", ".about-grid > *", ".stack", ".eval-slot", ".job-steps",
    ".empty-state", ".notices", ".list-head", ".prose-note", ".load-error",
    ".tour-copy", ".ticker-sec", ".cta", ".pop-once", ...(SCROLL_LINKED ? [] : [".pop"]),
  ];
  const SELECTOR = [...GROUPS, ...SINGLES].join(", ");

  /** Count an element's number up from 0 to its data-count. */
  function count(node, delay) {
    const to = Number(node.dataset.count);
    if (!Number.isFinite(to)) return;
    if (!on()) { node.textContent = String(to); return; }
    node.textContent = "0";
    setTimeout(() => {
      const start = performance.now();
      const frame = (now) => {
        const t = Math.min(1, (now - start) / COUNT_MS);
        node.textContent = String(Math.round(to * (1 - Math.pow(1 - t, 3))));
        if (t < 1) requestAnimationFrame(frame);
        else node.textContent = String(to);
      };
      requestAnimationFrame(frame);
    }, delay || 0);
  }

  /** What happens inside a block as it appears: rings fill, numbers count, charts replay. */
  function play(node, delay) {
    const within = (sel) => [...(node.matches(sel) ? [node] : []), ...node.querySelectorAll(sel)];
    for (const r of within(".ring")) {
      if (r.classList.contains("play")) continue;
      r.style.setProperty("--ring-delay", `${delay}ms`);
      r.classList.add("play");
    }
    for (const n of within("[data-count]")) {
      if (n.dataset.counted) continue;
      n.dataset.counted = "1";
      count(n, delay);
    }
    for (const n of within("[data-on-reveal]")) setTimeout(() => n.dispatchEvent(new CustomEvent("ss:reveal")), delay);
  }

  const io = CAN ? new IntersectionObserver((entries) => {
    const shown = entries.filter((e) => e.isIntersecting).map((e) => e.target);
    // In page order, so a row of cards appears left to right, top to bottom.
    shown.sort((a, b) => (a.compareDocumentPosition(b) & Node.DOCUMENT_POSITION_FOLLOWING ? -1 : 1));
    shown.forEach((node, i) => {
      io.unobserve(node);
      // A group may ask for a slower beat (data-stagger, ms), as the pipeline diagram does.
      const beat = Number((node.parentElement && node.parentElement.dataset.stagger) || STAGGER_MS);
      const delay = Math.min(i, MAX_STEPS) * beat;
      node.style.setProperty("--rd", `${delay}ms`);
      node.classList.add("in");
      play(node, delay);
      // Afterwards the block keeps only its own styles (its hover transitions, for one).
      setTimeout(() => node.removeAttribute("data-reveal"), delay + 750);
    });
  }, { rootMargin: "0px 0px -40px 0px" }) : null;

  /** Mark the blocks under `root` to appear as they come into view. Safe to call again. */
  function reveal(root) {
    if (!root || !on()) return;
    for (const node of root.querySelectorAll(SELECTOR)) {
      if (node.hasAttribute("data-reveal") || node.classList.contains("in")) continue;
      node.setAttribute("data-reveal", "");
      io.observe(node);
    }
  }

  /** Type `text` into `node` (aria-hidden: the caller keeps a readable copy), then leave a cursor. */
  function typeOut(node, text, delay) {
    if (!on()) { node.textContent = text; return; }
    const out = document.createElement("span");
    const cursor = document.createElement("span");
    cursor.className = "type-cursor";
    node.replaceChildren(out, cursor);
    let i = 0;
    setTimeout(function step() {
      if (!node.isConnected && i > 0) return;
      i += 1;
      out.textContent = text.slice(0, i);
      if (i < text.length) setTimeout(step, 16);
    }, delay || 0);
  }

  // A faint spotlight that follows the mouse over cards (CSS: .spot).
  const SPOT = ".job-card, .feature, .step-card, .job-tile, .gap-card, a.tile, .rule-cards > li, a.step-link, .stats-band";
  document.addEventListener("pointermove", (e) => {
    if (e.pointerType !== "mouse" || !on()) return;
    const card = e.target.closest && e.target.closest(SPOT);
    if (!card) return;
    const r = card.getBoundingClientRect();
    card.classList.add("spot");
    card.style.setProperty("--mx", `${Math.round(e.clientX - r.left)}px`);
    card.style.setProperty("--my", `${Math.round(e.clientY - r.top)}px`);
  }, { passive: true });

  window.SS = Object.assign(window.SS || {}, { motion: { on, reveal, count, play, typeOut } });
})();
