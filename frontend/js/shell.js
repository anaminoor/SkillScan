/* The layout around every page: navbar (current link, LIVE / MOCK DATA badge, mobile menu),
   the footer status bar, keyboard shortcuts, toasts, and small builders the pages share. */
(function () {
  const { el, clear, store, router, getStatus, loadMock, ApiError, motion } = window.SS;

  const nav = document.querySelector(".nav");
  const links = document.getElementById("nav-links");
  const burger = document.querySelector(".burger");
  const mode = document.getElementById("mode");
  const badge = mode.parentElement;

  // ---------- builders the pages share ----------

  /** [ LABEL ] with the bracketed word lit. */
  function label(text, extra) {
    return el("div", { class: "label" }, ["[ ", el("b", { text }), " ]", extra ? ` ${extra}` : null]);
  }

  /** The page's own heading block: label, h1, lede. */
  function pageHead(tag, title, lede) {
    return el("header", { class: "page-head" }, [
      label(tag), el("h1", { text: title }), lede ? el("p", { class: "lede", text: lede }) : null,
    ]);
  }

  /** [ 02 / FEATURES ] ——— and an h2. */
  function sectionHead(num, tag, title, text, id) {
    return el("div", { class: "section-head" }, [
      el("div", { class: "label sh-label" }, [
        el("span", {}, ["[ ", el("b", { text: String(num).padStart(2, "0") }), ` / ${tag} ]`]),
        el("span", { class: "rule", "aria-hidden": "true" }),
      ]),
      el("h2", { text: title, id }), text ? el("p", { text }) : null,
    ]);
  }

  // Pictures of real pages, from the sample data (DESIGN.md "Tour picture"). Retake them when those pages change.
  const TOUR = {
    results: {
      src: "assets/tour/results.webp", w: 2608, h: 857, url: "#/results",
      small: { src: "assets/tour/results-sm.webp", w: 832, h: 636 }, // phones: the summary only, legible at that size
      alt: "The Results page with the sample data: best match ML Engineer Intern at 93, average score 43, 8 jobs ranked, " +
        "top gaps Docker, AWS and CI/CD, and the first three ranked job cards.",
    },
    job: {
      src: "assets/tour/job.webp", w: 1658, h: 1530, url: "#/job/j_102",
      alt: "A job's detail page: Backend Developer (Python) at 52, a partial match, with 5 skills matched, 1 half credit, " +
        "4 missing and 2 critical gaps, above a skill radar of the job's ten skills.",
    },
    bullets: {
      src: "assets/tour/bullets.webp", w: 1658, h: 716, url: "#/job/j_101",
      alt: "The bullet rewriter: \"Built an image classifier using PyTorch\" reworded as \"Built a PyTorch image classifier\", " +
        "with copy, accept and reject buttons, and a second bullet marked already relevant.",
    },
    roadmap: {
      src: "assets/tour/roadmap.webp", w: 1658, h: 932, url: "#/roadmap",
      alt: "The Roadmap: the skills you already have, with how many jobs each counts for, then gap cards: Docker needed " +
        "by 3 of 8 jobs and AWS by 2 of 8, each with its jobs and a next step.",
    },
  };

  /** A picture of a real page in a HUD frame. opts: { badges: [{ pos: "tr", k, b, tone }], pop, caption }. */
  function shot(name, opts) {
    const t = TOUR[name];
    opts = opts || {};
    return el("div", { class: "shot-media" }, [
      el("figure", { class: `shot hud ${opts.pop || "pop"}` }, [
        el("div", { class: "shot-bar", "aria-hidden": "true" }, [el("i"), el("i"), el("i"), el("span", { class: "shot-url", text: `skillscan · ${t.url}` })]),
        el("picture", {}, [
          t.small ? el("source", { media: "(max-width: 640px)", srcset: t.small.src, width: String(t.small.w), height: String(t.small.h) }) : null,
          el("img", { src: t.src, width: String(t.w), height: String(t.h), alt: t.alt, loading: "lazy", decoding: "async" }),
        ]),
        ...(opts.badges || []).map((b) => el("span", { class: `badge-float float ${b.pos} ${b.tone || ""}`, "aria-hidden": "true" }, [
          el("span", { class: "k", text: b.k }), el("b", { text: b.b }),
        ])),
      ]),
      opts.caption ? el("p", { class: "shot-caption", text: opts.caption }) : null,
    ]);
  }

  /** "Run a scan first": for pages that need a result. With `preview` (a TOUR name), a picture of the page follows. */
  function emptyState(tag, title, text, preview) {
    const state = el("section", { class: "empty-state panel hud" }, [
      label(tag),
      el("h1", { text: title }),
      el("p", { text }),
      el("div", { class: "actions-row" }, [
        el("a", { class: "btn primary", href: "#/scan", text: "Start a scan" }),
        el("button", { class: "btn ghost", type: "button", text: "Try sample data", onclick: (e) => useSample(e.currentTarget) }),
      ]),
    ]);
    if (!preview) return state;
    return el("div", { class: "empty-wrap" }, [
      state,
      el("div", { class: "empty-preview" }, [shot(preview, {
        pop: "pop-once",
        caption: "From the sample data: what you will see here after a scan.",
      })]),
    ]);
  }

  function toast(text, opts) {
    opts = opts || {};
    const box = document.getElementById("toasts");
    const close = () => { clearTimeout(timer); node.remove(); };
    const node = el("div", { class: `toast ${opts.bad ? "bad" : ""}` }, [
      el("span", { text }),
      opts.href ? el("a", { href: opts.href, text: opts.link || "Open", onclick: close }) : null,
      el("button", { class: "x", type: "button", "aria-label": "Dismiss", text: "×", onclick: close }),
    ]);
    const life = opts.timeout || 10000;
    node.style.setProperty("--life", `${life}ms`); // the bar that runs down until it closes
    const timer = setTimeout(close, life);
    box.append(node);
  }

  // ---------- actions ----------

  /** Load the sample results and show them. `button` (optional) is disabled meanwhile. */
  async function useSample(button) {
    if (button) button.disabled = true;
    try {
      const data = await loadMock();
      store.setResult(data, { live: false, jdSent: false });
      router.navigate("#/results");
    } catch (e) {
      toast(e instanceof ApiError ? e.message : "Could not load the sample data.", { bad: true });
      if (button) button.disabled = false;
    }
  }

  /** A fresh scan form (unless one is running: then its log), on the Scan page. */
  function newScan() {
    if (window.SS.scanPage) window.SS.scanPage.fresh();
    router.navigate("#/scan");
  }

  // ---------- navbar ----------

  function setMenu(open) {
    links.classList.toggle("open", open);
    burger.setAttribute("aria-expanded", String(open));
  }
  burger.addEventListener("click", () => setMenu(!links.classList.contains("open")));
  document.addEventListener("click", (e) => {
    if (links.classList.contains("open") && !links.contains(e.target) && !burger.contains(e.target)) setMenu(false);
  });
  document.querySelectorAll("[data-new-scan]").forEach((a) => a.addEventListener("click", (e) => {
    e.preventDefault();
    newScan();
  }));
  document.getElementById("skip").addEventListener("click", (e) => {
    e.preventDefault(); // "#view" is not a route
    const target = document.querySelector("#view h1") || document.getElementById("view");
    target.setAttribute("tabindex", "-1");
    target.focus();
  });

  // The active-page underline slides from link to link (wide screens; the menu marks it otherwise).
  const navInner = links.parentElement;
  const ind = navInner.querySelector(".nav-ind");
  navInner.classList.add("has-ind");
  function placeIndicator() {
    const a = links.querySelector("a[aria-current='page']");
    if (!a || getComputedStyle(ind).display === "none") { ind.style.opacity = "0"; return; }
    const box = navInner.getBoundingClientRect();
    const r = a.getBoundingClientRect();
    ind.style.width = `${r.width}px`;
    ind.style.transform = `translate(${r.left - box.left}px, ${r.bottom - box.top - 2}px)`;
    ind.style.opacity = "1";
    if (!ind.classList.contains("ready")) requestAnimationFrame(() => ind.classList.add("ready"));
  }
  window.addEventListener("resize", placeIndicator);
  if (document.fonts) document.fonts.ready.then(placeIndicator);

  // Once the page scrolls, the navbar gains a shadow.
  let ticking = false;
  window.addEventListener("scroll", () => {
    if (ticking) return;
    ticking = true;
    requestAnimationFrame(() => { nav.classList.toggle("scrolled", window.scrollY > 8); ticking = false; });
  }, { passive: true });

  const routeBar = nav.querySelector(".route-bar");
  let renders = 0;
  router.onRender((current) => {
    setMenu(false);
    links.querySelectorAll("a[data-route]").forEach((a) => {
      if (a.dataset.route === current) a.setAttribute("aria-current", "page");
      else a.removeAttribute("aria-current");
    });
    placeIndicator();
    if (renders++ > 0) { // a page change, not the first load: the accent bar sweeps once
      routeBar.classList.remove("go");
      void routeBar.offsetWidth;
      routeBar.classList.add("go");
    }
    motion.reveal(document.getElementById("view"));
  });

  store.subscribe((s) => {
    const live = !s.result || s.live;
    mode.textContent = live ? "LIVE" : "MOCK DATA";
    badge.classList.toggle("mock", !live);
  });

  /** The Scan link pulses while a scan runs on another page. */
  function setBusy(busy) {
    links.querySelector('a[data-route="scan"]').classList.toggle("busy", busy);
  }

  // ---------- footer status bar ----------

  function statusLine(s) {
    const parts = [];
    const sep = () => el("span", { class: "sep", "aria-hidden": "true", text: "·" });
    parts.push(el("span", {}, [el("span", { class: "dot", "aria-hidden": "true" }), "backend ", el("b", { text: "online" })]));
    if (s.index === "ok") {
      parts.push(sep(), el("span", {}, [el("b", { text: String(s.jobs_indexed) }), ` ${s.jobs_indexed === 1 ? "job" : "jobs"} indexed`]));
    } else {
      parts.push(sep(), el("span", { class: "warn-text", text: s.index === "needs_rebuild" ? "job index needs a rebuild" : "job index unavailable" }));
    }
    const models = s.models || {};
    const names = [...new Set([models.main, models.fast].filter(Boolean))].join(" / ");
    parts.push(sep(), el("span", {}, ["llm ", el("b", { text: s.provider }), names ? ` ${names}` : s.provider === "mock" ? " (sample answers)" : null]));
    parts.push(sep(), el("span", { text: `v${s.version}` }), el("span", { class: "cursor", "aria-hidden": "true" }));
    return parts;
  }

  function keysHint() {
    return el("span", { class: "keys" }, [
      el("kbd", { text: "/" }), " search jobs  ", el("kbd", { text: "n" }), " new scan  ", el("kbd", { text: "esc" }), " close",
    ]);
  }

  function loadStatus() {
    const bar = document.getElementById("statusbar");
    getStatus().then((s) => {
      clear(bar).append(el("span", { class: "prompt", text: "skillscan:~$" }), ...statusLine(s), keysHint());
    }).catch(() => {
      clear(bar).append(
        el("span", { class: "prompt", text: "skillscan:~$" }),
        el("span", { class: "down" }, [el("span", { class: "dot", "aria-hidden": "true" }), "backend offline"]),
        el("button", { class: "mini", type: "button", text: "retry", onclick: loadStatus }),
        keysHint(),
      );
    });
  }

  // ---------- keyboard ----------

  function typing(target) {
    return target.closest && target.closest("input, textarea, select, [contenteditable=''], [contenteditable='true']");
  }
  document.addEventListener("keydown", (e) => {
    if (e.key === "Escape") {
      if (links.classList.contains("open")) { setMenu(false); burger.focus(); }
      return;
    }
    if (e.ctrlKey || e.metaKey || e.altKey || e.defaultPrevented || typing(e.target)) return;
    if (e.key === "/") {
      const search = document.getElementById("job-search");
      if (search) { e.preventDefault(); search.focus(); search.select(); }
    } else if (e.key === "n" || e.key === "N") {
      e.preventDefault();
      newScan();
    }
  });

  window.SS = Object.assign(window.SS || {}, {
    label, pageHead, sectionHead, emptyState, shot, toast, useSample, newScan, setBusy, loadStatus,
  });
})();
