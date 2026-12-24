/* Boot intro, once per page load: three terminal lines type out, the logo mark assembles and the
   name appears, then it fades. At most 2.5s; any key, click or tap skips it. The page is already
   rendered underneath, and the overlay is aria-hidden. Nothing at all under reduced motion, or
   when the site opens on Home (DESIGN.md). */
(function () {
  const { el, svg, reducedMotion } = window.SS;

  const LINES = ["$ skillscan", "> mode: in memory · nothing stored", "> radar online"];
  const TYPE_MS = 12; // per character: the lines are typed by about 1.0s
  const LINE_GAP_MS = 90;
  const LOGO_AT_MS = 1050; // the logo starts assembling (CSS delays in motion.css count from here)
  const FADE_AT_MS = 1950;
  const FADE_MS = 350; // the intro ends 2.3s after it starts

  /** The logo mark (as frontend/assets/logo-mark.svg), in parts that animate on their own. */
  function mark() {
    const s = svg("svg", { viewBox: "0 0 64 64", class: "boot-mark", focusable: "false" });
    const corners = svg("g", { class: "corners", fill: "none", stroke: "#00ff9c", "stroke-width": "3", "stroke-linecap": "square" });
    [["M4 16V4H16", "tl"], ["M48 4H60V16", "tr"], ["M60 48V60H48", "br"], ["M16 60H4V48", "bl"]]
      .forEach(([d, c]) => corners.append(svg("path", { d, class: c })));
    const rings = svg("g", { class: "rings", fill: "none", stroke: "#00ff9c" });
    rings.append(
      svg("circle", { cx: 32, cy: 32, r: 19, "stroke-width": "1.6", "stroke-opacity": "0.55" }),
      svg("circle", { cx: 32, cy: 32, r: 11, "stroke-width": "1.4", "stroke-opacity": "0.35" }),
      svg("path", { d: "M32 11V53M11 32H53", "stroke-width": "1", "stroke-opacity": "0.18" }),
    );
    const sweep = svg("g", { class: "sweep" });
    sweep.append(
      svg("path", { d: "M32 32 L32 13 A19 19 0 0 1 48.45 22.5 Z", fill: "#00ff9c", "fill-opacity": "0.3" }),
      svg("path", { d: "M32 32 L48.45 22.5", stroke: "#00ff9c", "stroke-width": "2", "stroke-linecap": "round" }),
    );
    const blips = svg("g", { class: "blips" });
    blips.append(
      svg("circle", { cx: 39, cy: 20.5, r: 2.8, fill: "#00ff9c", class: "b1" }),
      svg("circle", { cx: 23.5, cy: 41, r: 2, fill: "#ff5370", "fill-opacity": "0.85", class: "b2" }),
      svg("circle", { cx: 32, cy: 32, r: 1.8, fill: "#00ff9c", class: "b3" }),
    );
    s.append(corners, rings, sweep, blips);
    return s;
  }

  function word() {
    const letters = [..."SKILL"].map((c) => el("span", { text: c }))
      .concat([..."SCAN"].map((c) => el("span", { class: "hi", text: c })));
    letters.forEach((n, i) => { n.style.animationDelay = `${350 + i * 45}ms`; }); // from the assembly's start
    return el("div", { class: "boot-word" }, letters);
  }

  /** The site opens on Home: its headline and "Start scan" must show at once, so no intro. */
  function onHome() {
    return (location.hash.replace(/^#/, "").split("?")[0] || "/") === "/";
  }

  function run() {
    if (reducedMotion() || onHome()) return;
    const term = el("div", { class: "boot-term" });
    const logo = el("div", { class: "boot-logo" }, [mark(), word()]);
    const overlay = el("div", { class: "boot", "aria-hidden": "true" }, [
      term, logo, el("div", { class: "boot-skip", text: "[ press any key to skip ]" }),
    ]);
    const timers = [];
    let gone = false;

    function finish(fast) {
      if (gone) return;
      gone = true;
      timers.forEach(clearTimeout);
      window.removeEventListener("keydown", skip, true);
      window.removeEventListener("pointerdown", skip, true);
      overlay.style.setProperty("--fade", `${fast ? 150 : FADE_MS}ms`);
      overlay.classList.add("leaving");
      setTimeout(() => overlay.remove(), fast ? 160 : FADE_MS + 10);
    }
    function skip() { finish(true); }

    // Type the lines, one character at a time.
    let at = 120;
    LINES.forEach((text) => {
      const line = el("div", { class: "boot-line" });
      term.append(line);
      [...text].forEach((ch, i) => {
        timers.push(setTimeout(() => { line.textContent = text.slice(0, i + 1); }, at + i * TYPE_MS));
      });
      at += text.length * TYPE_MS + LINE_GAP_MS;
    });
    timers.push(setTimeout(() => overlay.classList.add("assemble"), LOGO_AT_MS));
    timers.push(setTimeout(() => finish(false), FADE_AT_MS));

    window.addEventListener("keydown", skip, true);
    window.addEventListener("pointerdown", skip, true);
    document.body.append(overlay);
  }

  window.SS = Object.assign(window.SS || {}, { boot: run });
})();
