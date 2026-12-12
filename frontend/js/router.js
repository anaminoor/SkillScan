/* A small hash router: #/, #/scan, #/job/:id ... Each page is
   { title: string | (params) => string, nav: "results", render(params) -> Node, leave?() }.
   Pages render into <main id="view">; the old page's leave() runs first (to stop charts, timers). */
(function () {
  const { reducedMotion } = window.SS;
  const routes = [];
  let notFound = null;
  let active = null;
  let firstRender = true;
  const after = [];

  /** route("/job/:id", page): ":name" matches one path segment. */
  function route(path, page) {
    const keys = [];
    const pattern = path.replace(/:(\w+)/g, (_, k) => { keys.push(k); return "([^/]+)"; });
    routes.push({ re: new RegExp(`^${pattern}$`), keys, page });
  }

  function path() {
    const raw = location.hash.replace(/^#/, "") || "/";
    return raw.length > 1 ? raw.replace(/\/+$/, "") : raw; // "#/scan/" is "#/scan"
  }

  function match(p) {
    for (const r of routes) {
      const m = r.re.exec(p);
      if (!m) continue;
      const params = {};
      try {
        r.keys.forEach((k, i) => { params[k] = decodeURIComponent(m[i + 1]); });
      } catch (e) {
        return null; // a broken %-escape: no such page
      }
      return { page: r.page, params };
    }
    return null;
  }

  function render() {
    const view = document.getElementById("view");
    const found = match(path()) || { page: notFound, params: { path: path() } };
    if (active && active.page.leave) active.page.leave();
    active = found;
    const node = found.page.render(found.params);
    view.replaceChildren(node);
    const title = typeof found.page.title === "function" ? found.page.title(found.params) : found.page.title;
    document.title = title ? `${title} · SkillScan` : "SkillScan · Find the gap. Close it.";
    if (!reducedMotion()) {
      view.classList.remove("view-enter");
      void view.offsetWidth; // restart the animation
      view.classList.add("view-enter");
    }
    if (!firstRender) {
      window.scrollTo(0, 0);
      // Screen readers and keyboards start at the new page's heading, not the link they left.
      const heading = view.querySelector("h1");
      if (heading) {
        heading.setAttribute("tabindex", "-1");
        heading.focus({ preventScroll: true });
      }
    }
    firstRender = false;
    for (const fn of after) fn(found.page.nav || "", found.params);
  }

  /** Go to a hash such as "#/results"; renders again if already there. */
  function navigate(hash) {
    if (location.hash === hash || (hash === "#/" && !location.hash)) render();
    else location.hash = hash;
  }

  function start(fallback) {
    notFound = fallback;
    window.addEventListener("hashchange", render);
    render();
  }

  window.SS = Object.assign(window.SS || {}, {
    router: {
      route, start, navigate, render,
      /** fn(nav, params) after every render: the shell marks the current link. */
      onRender(fn) { after.push(fn); },
      current() { return active; },
      path,
    },
  });
})();
