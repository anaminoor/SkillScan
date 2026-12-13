/* Line icons (DESIGN.md "Line icons"): inline SVG on a 24px grid, 1.5px strokes, no fills.
   Decorative: always aria-hidden, the text beside them says what they mean. */
(function () {
  const { svg } = window.SS;

  const PATHS = {
    doc: ["M7 3h7l4 4v14H7z", "M14 3v4h4", "M10 12h5", "M10 15h5", "M10 18h3"],
    search: ["M11 5a6 6 0 1 0 0 12a6 6 0 1 0 0-12z", "M15.5 15.5L20 20", "M8.5 11h5"],
    radar: ["M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18z", "M12 7a5 5 0 1 0 0 10a5 5 0 1 0 0-10z", "M12 12l6-6"],
    gauge: ["M4 17a8 8 0 0 1 16 0", "M12 17l4-5", "M7 17h-1", "M18 17h-1"],
    pen: ["M4 20l4-1L19 8l-3-3L5 16z", "M14 7l3 3"],
    shield: ["M12 3l7 3v6c0 4.5-3 7.5-7 9c-4-1.5-7-4.5-7-9V6z", "M9 12l2 2l4-4"],
    cap: ["M2 9l10-5l10 5l-10 5z", "M6 11v5c0 1.5 3 3 6 3s6-1.5 6-3v-5", "M22 9v6"],
    switch: ["M4 8h14", "M15 5l3 3l-3 3", "M20 16H6", "M9 13l-3 3l3 3"],
    target: ["M12 4a8 8 0 1 0 0 16a8 8 0 1 0 0-16z", "M12 9a3 3 0 1 0 0 6a3 3 0 1 0 0-6z", "M12 1v4", "M12 19v4", "M1 12h4", "M19 12h4"],
    clock: ["M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18z", "M12 7v5l3 2"],
    lock: ["M6 11h12v10H6z", "M8 11V8a4 4 0 0 1 8 0v3", "M12 15v2"],
  };

  /** icon("radar") -> <svg> */
  function icon(name, cls) {
    const s = svg("svg", { viewBox: "0 0 24 24", class: `ico ${cls || ""}`, "aria-hidden": "true", focusable: "false" });
    for (const d of PATHS[name] || []) s.append(svg("path", { d }));
    return s;
  }

  window.SS = Object.assign(window.SS || {}, { icon });
})();
