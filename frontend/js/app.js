/* Registers the pages with the router and starts it. */
(function () {
  const { el, router, label, homePage, scanPage, resultsPage, jobPage, roadmapPage, jobsPage, aboutPage, loadStatus } = window.SS;

  const notFound = {
    title: "Not found",
    nav: "",
    render(params) {
      return el("section", { class: "empty-state panel hud not-found" }, [
        label("404 · NO SIGNAL"),
        el("h1", { text: "Nothing on the radar here" }),
        el("p", { text: `There is no page at ${params.path}. It may have moved, or the link is mistyped.` }),
        el("div", { class: "actions-row" }, [
          el("a", { class: "btn primary", href: "#/", text: "Go home" }),
          el("a", { class: "btn ghost", href: "#/scan", text: "Start a scan" }),
        ]),
      ]);
    },
  };

  router.route("/", homePage);
  router.route("/scan", scanPage);
  router.route("/results", resultsPage);
  router.route("/job/:id", jobPage);
  router.route("/roadmap", roadmapPage);
  router.route("/jobs", jobsPage);
  router.route("/about", aboutPage);
  loadStatus();
  router.start(notFound);
})();
