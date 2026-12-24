/* Skill radar (Chart.js): your skills (green fill) vs the job's required skills (outline). */
(function () {
  const { el, reducedMotion } = window.SS;

  function css(name) {
    return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
  }

  /** Axes = every skill the job asks for; matched, then partial (half), then missing. */
  function axesFor(m) {
    const labels = [...m.matched_skills, ...m.partial_skills.map((p) => p.skill), ...m.missing_skills.map((g) => g.skill)];
    const mine = [...m.matched_skills.map(() => 100), ...m.partial_skills.map(() => 50), ...m.missing_skills.map(() => 0)];
    return { labels, mine };
  }

  function build(m) {
    const canvas = el("canvas", { role: "img" });
    const wrap = el("div", { class: "radar-wrap" }, [canvas]);
    let chart = null;
    let levels = [];
    let labels = [];
    let hovered = () => {};

    function options() {
      const grid = "rgba(201, 209, 217, 0.14)";
      return {
        responsive: true, maintainAspectRatio: false,
        animation: reducedMotion() ? false : { duration: 600 },
        layout: { padding: 4 },
        // Hovering a point names its skill, so the page can light it in the lists (onHover).
        onHover: (evt, active) => hovered(active.length ? labels[active[0].index] : null),
        scales: {
          r: {
            min: 0, max: 100, ticks: { display: false, stepSize: 25 },
            grid: { color: grid }, angleLines: { color: grid },
            pointLabels: {
              font: { family: css("--font-mono"), size: 11 },
              color: (ctx) => css({ 100: "--accent", 50: "--warn" }[levels[ctx.index]] || "--danger"),
            },
          },
        },
        plugins: {
          legend: { position: "bottom", labels: { color: css("--text-label"), font: { family: css("--font-mono"), size: 11 }, boxWidth: 14, boxHeight: 8 } },
          tooltip: {
            backgroundColor: css("--surface"), borderColor: css("--border"), borderWidth: 1,
            titleFont: { family: css("--font-mono") }, bodyFont: { family: css("--font-mono") },
            callbacks: {
              label: (c) => (c.datasetIndex === 0
                ? { 100: "You have this", 50: "Related or still learning: counts half" }[c.raw] || "Missing from your resume"
                : "Required by this job"),
            },
          },
        },
      };
    }

    function datasets(m) {
      const { labels, mine } = axesFor(m);
      const accent = css("--accent");
      return {
        labels,
        datasets: [
          { label: "Your skills", data: mine, backgroundColor: "rgba(0, 255, 156, 0.22)", borderColor: accent, borderWidth: 2,
            pointBackgroundColor: accent, pointBorderColor: accent, pointRadius: 3 },
          { label: "Job requires", data: labels.map(() => 100), backgroundColor: "transparent", borderColor: css("--text"),
            borderWidth: 1.5, borderDash: [5, 4], pointRadius: 0, pointHoverRadius: 3 },
        ],
      };
    }

    function describe(m) {
      const partial = m.partial_skills.length;
      const total = m.matched_skills.length + partial + m.missing_skills.length;
      canvas.setAttribute("aria-label",
        `Skill radar for ${m.title}: you cover ${m.matched_skills.length} of ${total} required skills` +
        (partial ? ` and ${partial} partly.` : "."));
    }

    function update(next) {
      levels = axesFor(next).mine;
      labels = axesFor(next).labels;
      describe(next);
      const d = datasets(next);
      if (!chart) {
        chart = new window.Chart(canvas, { type: "radar", data: d, options: options() });
      } else {
        chart.data = d;
        chart.update();
      }
    }

    /** Light `skill`'s point on the chart, with its tooltip, as if hovered; null clears it. */
    function highlight(skill) {
      if (!chart) return;
      const i = skill == null ? -1 : labels.indexOf(skill);
      if (i < 0) {
        chart.setActiveElements([]);
        chart.tooltip.setActiveElements([], { x: 0, y: 0 });
      } else {
        const point = chart.getDatasetMeta(0).data[i];
        const active = [{ datasetIndex: 0, index: i }];
        chart.setActiveElements(active);
        chart.tooltip.setActiveElements(active, { x: point.x, y: point.y });
      }
      chart.update(reducedMotion() ? "none" : undefined);
    }

    update(m);
    return {
      node: wrap, update, highlight,
      onHover(fn) { hovered = fn || (() => {}); },
      destroy() { if (chart) chart.destroy(); chart = null; },
    };
  }

  window.SS = Object.assign(window.SS || {}, { buildRadar: build });
})();
