/* Results (#/results): the ranked jobs of the result in memory, or "Run a scan first". */
(function () {
  const { el, buildDashboard, store, emptyState, newScan } = window.SS;

  const page = {
    title: "Results",
    nav: "results",
    render() {
      if (!store.result) {
        return emptyState("NO RESULTS", "Run a scan first",
          "Results live only in this tab and are gone after a reload. Scan your resume, or look around with the sample data.");
      }
      const root = el("section", { class: "results-page", "aria-label": "Results" });
      buildDashboard(root, store.result, newScan, { live: store.live, jdSent: store.jdSent });
      return root;
    },
  };

  window.SS = Object.assign(window.SS || {}, { resultsPage: page });
})();
