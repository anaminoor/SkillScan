/* Hash router: "#/path/part" -> a page's render(root, params). A render may return a cleanup
   function, called before the next page renders (to destroy a chart, say). */
(function () {
  const { clear } = window.SS;

  const routes = []; // { parts: ["job", ":id"], page }
  let notFound = null;
  let cleanup = null;
  let first = true;
  const after = new Set();

  /** pattern: "/", "/scan", "/job/:id". page: { title, render(root, params) }. */
  function add(pattern, page) {
    routes.push({ parts: pattern.split("/").filter(Boolean), page });
  }

  function current() {
    const raw = location.hash.replace(/^#/, "") || "/";
    return raw.startsWith("/") ? raw : "/" + raw;
  }

  function match(path) {
    const parts = path.split("/").filter(Boolean);
    for (const r of routes) {
      if (r.parts.length !== parts.length) continue;
      const params = {};
      let ok = true;
      r.parts.forEach((p, i) => {
        if (p.startsWith(":")) {
          try { params[p.slice(1)] = decodeURIComponent(parts[i]); } catch (e) { ok = false; }
        } else if (p !== parts[i]) ok = false;
      });
      if (ok) return { page: r.page, params, key: r.parts[0] || "" };
    }
    return { page: notFound, params: { path }, key: null };
  }

  function render() {
    const root = document.getElementById("view");
    const path = current();
    const { page, params, key } = match(path);
    if (typeof cleanup === "function") cleanup();
    cleanup = null;
    clear(root);
    const title = typeof page.title === "function" ? page.title(params) : page.title;
    document.title = title ? `${title} · SkillScan` : "SkillScan";
    cleanup = page.render(root, params);
    after.forEach((fn) => fn(key, path));
    window.scrollTo(0, 0);
    // After a navigation (not on first load), move focus to the new page's heading.
    if (!first) {
      const heading = root.querySelector("h1") || root;
      if (heading !== root) heading.setAttribute("tabindex", "-1");
      heading.focus({ preventScroll: true });
    }
    first = false;
  }

  window.SS = Object.assign(window.SS || {}, {
    router: {
      add,
      fallback(page) { notFound = page; },
      /** fn(routeKey, path) after each page renders: "" for home, "scan", "job"..., null for 404. */
      onChange(fn) { after.add(fn); },
      go(hash) {
        if (location.hash === hash) render();
        else location.hash = hash;
      },
      current,
      start() {
        window.addEventListener("hashchange", render);
        render();
      },
    },
  });
})();
