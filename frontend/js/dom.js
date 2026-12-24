/* Tiny DOM helpers. Always uses textContent, never innerHTML (safe by default). */
(function () {
  function el(tag, attrs, children) {
    const node = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (v === false || v == null) continue;
      if (k === "class") node.className = v;
      else if (k === "text") node.textContent = v;
      else if (k.startsWith("on")) node.addEventListener(k.slice(2), v);
      else node.setAttribute(k, v === true ? "" : v);
    }
    for (const c of [].concat(children || [])) {
      if (c == null) continue;
      node.append(c.nodeType ? c : document.createTextNode(String(c)));
    }
    return node;
  }

  function clear(node) { node.replaceChildren(); return node; }

  function reducedMotion() {
    return window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  const SVG_NS = "http://www.w3.org/2000/svg";
  function svg(tag, attrs) {
    const n = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) n.setAttribute(k, v);
    return n;
  }

  const RING_MS = 1100; // as --dur-ring in tokens.css

  /** Count node's text up from 0 to `to` over ms, after delay ms, easing out like the ring fill.
      With reduced motion the number is simply shown. */
  function countUp(node, to, ms, delay) {
    if (reducedMotion() || !window.requestAnimationFrame) {
      node.textContent = String(to);
      return;
    }
    node.textContent = "0";
    setTimeout(() => {
      const t0 = performance.now();
      const tick = (t) => {
        const p = Math.min(1, (t - t0) / ms);
        node.textContent = String(Math.round(to * (1 - Math.pow(1 - p, 3))));
        if (p < 1) requestAnimationFrame(tick);
      };
      requestAnimationFrame(tick);
    }, delay || 0);
  }

  /** Match ring, score 0-100: it fills while its number counts up, starting after delay ms. */
  function ring(score, large, delay) {
    const r = 22, circ = 2 * Math.PI * r;
    const tone = score >= 70 ? "hi" : score >= 45 ? "mid" : "lo";
    const wrap = el("div", {
      class: `ring ${tone} ${large ? "lg" : ""} ${reducedMotion() ? "static" : "animate"}`,
      role: "img", "aria-label": `Match score ${score} out of 100`,
    });
    const s = svg("svg", { viewBox: "0 0 50 50", "aria-hidden": "true" });
    s.append(svg("circle", { class: "track", cx: 25, cy: 25, r }));
    const fill = svg("circle", { class: "fill", cx: 25, cy: 25, r });
    fill.style.setProperty("--circ", circ.toFixed(2));
    fill.style.setProperty("--offset", (circ * (1 - score / 100)).toFixed(2));
    if (delay) fill.style.animationDelay = `${delay}ms`;
    s.append(fill);
    const num = el("div", { class: "num", "aria-hidden": "true", text: String(score) });
    wrap.append(s, num);
    countUp(num, score, RING_MS, delay);
    return wrap;
  }

  /** A number that may count up as it scrolls into view (motion.js). Screen readers read `value`
      (visually hidden text); the visible copy beside it is aria-hidden and is what counts. Until
      then, and with no motion or no script for it, it shows `value`. */
  function countable(value, decimals) {
    const text = Number(value).toFixed(decimals || 0);
    return el("span", { class: "count", "data-count": String(value), "data-decimals": String(decimals || 0) }, [
      el("span", { class: "sr-only", text }),
      // As wide as its final value from the start, so the text after it never moves while it counts.
      el("span", { class: "count-shown", "aria-hidden": "true", text, style: `min-width:${text.length}ch` }),
    ]);
  }

  /** A "[ NAME ] rest" label; `as` is its element (a div unless given, such as "h2"). */
  function tag(name, rest, cls, as) {
    return el(as || "div", { class: `label ${cls || ""}` }, ["[ ", el("b", { text: name }), " ]", rest ? ` ${rest}` : null]);
  }

  /** A link to a route of this site: "#/scan", or route("job", id). */
  function route(...parts) {
    return "#/" + parts.map((p) => encodeURIComponent(p)).join("/");
  }

  window.SS = Object.assign(window.SS || {}, { el, svg, clear, ring, countUp, countable, reducedMotion, tag, route });
})();
