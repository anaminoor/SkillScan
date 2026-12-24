/* Small motions: the scan line that sweeps down on each page change, and the tilt and glow of job
   cards under a mouse or pen. Both are off under prefers-reduced-motion. */
(function () {
  const { el, reducedMotion, router } = window.SS;

  const MAX_TILT = 4; // degrees
  const FINE = window.matchMedia("(hover: hover) and (pointer: fine)");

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

  window.SS = Object.assign(window.SS || {}, { tilt });
})();
