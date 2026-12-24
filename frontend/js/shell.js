/* The parts every page shares: navbar with the logo and the LIVE / MOCK DATA badge, the mobile
   menu, the footer, the skip link and small toasts. */
(function () {
  const { el, clear, store, router, reducedMotion } = window.SS;

  const LINKS = [
    { key: "", href: "#/", text: "Home" },
    { key: "scan", href: "#/scan", text: "Scan" },
    { key: "results", href: "#/results", text: "Results", also: ["job"] },
    { key: "roadmap", href: "#/roadmap", text: "Roadmap" },
    { key: "jobs", href: "#/jobs", text: "Jobs" },
    { key: "about", href: "#/about", text: "About" },
  ];
  const NARROW = window.matchMedia("(max-width: 720px)");

  /** Hovering, focusing or tapping the logo runs one fast radar sweep over its mark (motion.css). */
  function logoSweep(brand) {
    const layer = el("span", { class: "logo-sweep", "aria-hidden": "true" });
    brand.append(layer);
    const play = (e) => {
      if (reducedMotion() || (e.type === "pointerenter" && e.pointerType === "touch")) return;
      if (e.type === "focus" && !brand.matches(":focus-visible")) return;
      brand.classList.remove("sweeping");
      void layer.offsetWidth; // restart the animation
      brand.classList.add("sweeping");
    };
    brand.addEventListener("pointerenter", play);
    brand.addEventListener("pointerdown", play);
    brand.addEventListener("focus", play);
    layer.addEventListener("animationend", () => brand.classList.remove("sweeping"));
  }

  function buildNav(top) {
    const brand = el("a", { class: "brand", href: "#/", "aria-label": "SkillScan home" }, [
      el("img", { class: "logo-full", src: "assets/logo-full.svg", alt: "", width: "170", height: "32" }),
      el("img", { class: "logo-mark", src: "assets/logo-mark.svg", alt: "", width: "32", height: "32" }),
    ]);
    logoSweep(brand);
    const links = LINKS.map((l) => el("li", {}, [el("a", { href: l.href, "data-key": l.key, text: l.text })]));
    const list = el("ul", { class: "nav-links", id: "nav-links" }, links);
    const nav = el("nav", { class: "nav", "aria-label": "Main" }, [list]);
    const mode = el("span", { id: "mode", text: "LIVE" });
    const badge = el("div", { class: "status", title: "LIVE: real analyses. MOCK DATA: the sample results." }, [el("i"), mode]);
    const toggle = el("button", {
      class: "menu-toggle", type: "button", "aria-expanded": "false", "aria-controls": "nav-links",
    }, ["[ ", el("b", { text: "MENU" }), " ]"]);

    function setOpen(open, refocus) {
      top.classList.toggle("open", open);
      toggle.setAttribute("aria-expanded", String(open));
      toggle.querySelector("b").textContent = open ? "CLOSE" : "MENU";
      if (!open && refocus) toggle.focus();
    }
    toggle.addEventListener("click", () => setOpen(!top.classList.contains("open")));
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && top.classList.contains("open")) setOpen(false, true);
    });
    list.addEventListener("click", (e) => { if (e.target.closest("a")) setOpen(false); });
    NARROW.addEventListener("change", () => setOpen(false));

    top.append(el("div", { class: "top-inner" }, [brand, nav, badge, toggle]));

    router.onChange((key) => {
      setOpen(false);
      list.querySelectorAll("a").forEach((a) => {
        const l = LINKS.find((x) => x.key === a.dataset.key);
        const on = key !== null && (l.key === key || (l.also || []).includes(key));
        if (on) a.setAttribute("aria-current", "page");
        else a.removeAttribute("aria-current");
      });
    });

    store.subscribe((state) => {
      const live = !state || state.how.live;
      mode.textContent = live ? "LIVE" : "MOCK DATA";
      badge.classList.toggle("mock", !live);
    });
  }

  function buildFooter(foot) {
    foot.append(el("div", { class: "foot-inner" }, [
      el("div", { class: "foot-line" }, [
        el("span", { class: "prompt-sign", text: "$" }), " skillscan ",
        el("span", { class: "dim", text: "· resumes processed in memory, never stored" }),
      ]),
      el("nav", { class: "foot-links", "aria-label": "Footer" }, [
        el("a", { href: "#/about", text: "How it works" }),
        el("a", { href: "#/jobs", text: "Browse jobs" }),
        el("a", { href: "#/scan", text: "Start a scan" }),
      ]),
    ]));
  }

  /** The skip link jumps to the page without touching the hash (the router owns it). */
  function wireSkip() {
    const skip = document.getElementById("skip");
    skip.addEventListener("click", (e) => {
      e.preventDefault();
      const view = document.getElementById("view");
      const heading = view.querySelector("h1");
      if (heading) {
        heading.setAttribute("tabindex", "-1");
        heading.focus();
      } else view.focus();
    });
  }

  /** A short message in the corner, with an optional link; gone after a while. */
  function toast(message, link) {
    const box = document.getElementById("toasts");
    const item = el("div", { class: "toast fade-in", role: "status" }, [
      el("span", { text: message }),
      link ? el("a", { href: link.href, text: link.text }) : null,
    ]);
    box.append(item);
    setTimeout(() => item.remove(), 12000);
  }

  function start() {
    buildNav(document.getElementById("top"));
    buildFooter(document.getElementById("foot"));
    wireSkip();
  }

  const SCAN_SENDS_NOTHING = "Scanning sends nothing to an AI provider: your resume is read on the server.";
  const PROVIDER_UNKNOWN = `${SCAN_SENDS_NOTHING} "Tailor my bullets" on a job sends only that job's selected ` +
    "bullets (1 to 3 lines) to the AI provider the server uses.";

  /** What happens to resume text, naming the AI provider the server actually uses (GET /api/provider). */
  function providerText(info) {
    if (!info) return PROVIDER_UNKNOWN;
    if (!info.sends_resume) {
      return `${SCAN_SENDS_NOTHING} This server runs in demo mode with no AI provider, so nothing ever leaves it.`;
    }
    const model = info.model ? ` (${info.model})` : "";
    return `${SCAN_SENDS_NOTHING} "Tailor my bullets" on a job sends only that job's selected bullets ` +
      `(1 to 3 lines) to ${info.name}${model}; ${info.name}'s data terms apply.`;
  }

  /** An element (`tagName`, such as "li" or "span") holding providerText, filled in once the server says. */
  function providerNote(tagName, cls) {
    const node = el(tagName, { class: `provider-note ${cls || ""}`.trim(), text: providerText(null) });
    window.SS.loadProvider().then((info) => { node.textContent = providerText(info); }, () => {});
    return node;
  }

  /** "Run a scan first", for pages that need a result. */
  function needScan(root, what) {
    clear(root).append(el("section", { class: "page empty-state" }, [
      el("div", { class: "label" }, ["[ ", el("b", { text: "NO SCAN" }), " ]"]),
      el("h1", { text: "Run a scan first" }),
      el("p", { class: "lede", text: `${what} Results stay in this tab only, so a reload clears them.` }),
      el("div", { class: "buttons" }, [
        el("a", { class: "btn", href: "#/scan", text: "Start scan" }),
        sampleButton("Try sample data"),
      ]),
      el("p", { class: "sample-error hidden", role: "alert" }),
    ]));
  }

  /** A button that loads the sample results and opens Results. Errors go to a .sample-error near it. */
  function sampleButton(text, cls) {
    const btn = el("button", { class: `btn ${cls || "ghost"}`, type: "button", text });
    btn.addEventListener("click", async () => {
      const page = btn.closest("section") || document;
      const msg = page.querySelector(".sample-error");
      btn.disabled = true;
      btn.textContent = "Loading sample...";
      try {
        const data = await window.SS.loadMock();
        store.set(data, { live: false, jdSent: false });
        router.go("#/results");
      } catch (e) {
        btn.disabled = false;
        btn.textContent = text;
        if (msg) {
          msg.textContent = `✗ ${e.message || "Could not load the sample data."}`;
          msg.classList.remove("hidden");
        }
      }
    });
    return btn;
  }

  window.SS = Object.assign(window.SS || {}, { shell: { start, toast, needScan, sampleButton, providerNote } });
})();
