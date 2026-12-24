/* Download report: an A4 PDF built in the browser from the result in memory, then downloaded at
   once as SkillScan_Report_YYYY-MM-DD.pdf (no print dialog). Nothing is sent to the server and
   nothing is kept in browser storage: the only requests are for the PDF library and its font,
   static files loaded on the first click (vendor/). The object URL is revoked straight after the
   download starts. The full resume text is left out: only skills, scores, gaps and bullets.
   makePdf() is pure (no DOM), so a test runs it in Node with the same jsPDF. */
(function () {
  const LIB_SRC = "vendor/jspdf.umd.min.js";
  const FONT_FILES = { normal: "vendor/fonts/DejaVuSans.ttf", bold: "vendor/fonts/DejaVuSans-Bold.ttf" };
  const FONT = "DejaVu"; // DejaVu Sans: accents, Greek, Cyrillic, arrows (→) and other symbols
  const LIVE_SITE = "https://skillscan-os1h.onrender.com";
  const DISCLAIMER = "Scores are guidance, not hiring decisions.";
  const TOP_JOBS = 5;
  const TOP_GAPS = 5;
  const ROADMAP_ROWS = 10;

  // A4 in millimetres. Type sizes are in points; 1 pt = 0.3528 mm.
  const PAGE = { w: 210, h: 297 };
  const M = { left: 18, right: 18, top: 16, bottom: 22 };
  const WIDTH = PAGE.w - M.left - M.right;
  const PT = 0.3528;
  const LEAD = 1.32;
  const COLOR = {
    text: [17, 24, 39], muted: [75, 85, 99], faint: [140, 148, 160], rule: [214, 218, 224],
    green: [4, 132, 92], greenSoft: [167, 226, 201], greenTint: [226, 246, 237],
    amber: [168, 84, 6], red: [178, 32, 32],
  };

  const pad = (n) => String(n).padStart(2, "0");
  /** The local date as YYYY-MM-DD. */
  function localDate(now) {
    return `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`;
  }
  function fileName(now) {
    return `SkillScan_Report_${localDate(now || new Date())}.pdf`;
  }
  /** One line of text: composed accents (NFC, so "é" is one glyph), no line breaks. */
  function clean(text) {
    return String(text == null ? "" : text).normalize("NFC").replace(/\s+/g, " ").trim();
  }
  function joined(items) {
    return items.length ? items.map(clean).join(", ") : "none";
  }
  function scoreColor(score) {
    return score >= 70 ? COLOR.green : score >= 45 ? COLOR.amber : COLOR.red;
  }
  /** The link in the footer: this site when it is served from the web, else the live site. */
  function siteLink(loc) {
    if (loc && loc.protocol === "https:" && !/^(localhost|127\.0\.0\.1|\[::1\])$/.test(loc.hostname)) return loc.origin;
    return LIVE_SITE;
  }

  /** The PDF for a result. jsPDF: the library's class; fonts: {normal, bold} as base64 TTF. */
  function makePdf(jsPDF, fonts, state, opts) {
    const SS = window.SS;
    const now = (opts && opts.now) || new Date();
    const site = (opts && opts.site) || LIVE_SITE;
    const { data, how, decisions } = state;
    const sample = how.live === false;
    const date = localDate(now);
    const title = sample ? "SkillScan sample report" : "SkillScan report";
    const doc = new jsPDF({ unit: "mm", format: "a4", compress: true });
    doc.addFileToVFS("DejaVuSans.ttf", fonts.normal);
    doc.addFont("DejaVuSans.ttf", FONT, "normal");
    doc.addFileToVFS("DejaVuSans-Bold.ttf", fonts.bold);
    doc.addFont("DejaVuSans-Bold.ttf", FONT, "bold");
    doc.setProperties({ title, subject: "Skill gaps and job matches", author: "SkillScan", creator: "SkillScan",
      keywords: sample ? "sample report" : "report" });
    if (doc.setLanguage) doc.setLanguage("en");

    // ---------------------------------------------------------------- drawing helpers
    let y = M.top;
    const bottom = PAGE.h - M.bottom;

    function font(size, style, color) {
      doc.setFont(FONT, style || "normal");
      doc.setFontSize(size);
      doc.setTextColor(...(color || COLOR.text));
    }
    function wrap(text, size, style, width) {
      font(size, style);
      return doc.splitTextToSize(clean(text), width);
    }
    const lineH = (size) => size * PT * LEAD;

    /** The logo mark (as frontend/assets/logo-mark.svg, 64 units square), `size` mm wide. */
    function logo(x0, y0, size) {
      const s = size / 64;
      const P = (px, py) => [x0 + px * s, y0 + py * s];
      const path = (points, style) => {
        const abs = points.map(([px, py]) => P(px, py));
        let [cx, cy] = abs[0];
        const rel = abs.slice(1).map(([px, py]) => { const d = [px - cx, py - cy]; cx = px; cy = py; return d; });
        doc.lines(rel, abs[0][0], abs[0][1], [1, 1], style, style === "F");
      };
      doc.setLineCap("square");
      doc.setDrawColor(...COLOR.green);
      doc.setLineWidth(3 * s);
      [[[4, 16], [4, 4], [16, 4]], [[48, 4], [60, 4], [60, 16]], [[60, 48], [60, 60], [48, 60]], [[16, 60], [4, 60], [4, 48]]]
        .forEach((pts) => path(pts, "S"));
      doc.setLineCap("butt");
      doc.setDrawColor(...COLOR.greenSoft);
      doc.setLineWidth(1.6 * s);
      doc.circle(...P(32, 32), 19 * s, "S");
      doc.setLineWidth(1.4 * s);
      doc.circle(...P(32, 32), 11 * s, "S");
      doc.setDrawColor(...COLOR.greenTint);
      doc.setLineWidth(1 * s);
      doc.line(...P(32, 11), ...P(32, 53));
      doc.line(...P(11, 32), ...P(53, 32));
      // The sweep: a wedge from straight up to 60 degrees clockwise, then its leading edge.
      const arc = [];
      for (let a = -90; a <= -30; a += 6) arc.push([32 + 19 * Math.cos(a * Math.PI / 180), 32 + 19 * Math.sin(a * Math.PI / 180)]);
      doc.setFillColor(...COLOR.greenSoft);
      path([[32, 32], ...arc], "F");
      doc.setDrawColor(...COLOR.green);
      doc.setLineWidth(2 * s);
      doc.line(...P(32, 32), ...P(48.45, 22.5));
      doc.setFillColor(...COLOR.green);
      doc.circle(...P(39, 20.5), 2.8 * s, "F");
      doc.circle(...P(32, 32), 1.8 * s, "F");
      doc.setFillColor(...COLOR.red);
      doc.circle(...P(23.5, 41), 2 * s, "F");
    }

    function sampleBadge(rightX, topY, size) {
      font(size, "bold", COLOR.amber);
      const text = "SAMPLE REPORT";
      const w = doc.getTextWidth(text) + 4;
      doc.setDrawColor(...COLOR.amber);
      doc.setLineWidth(0.35);
      doc.roundedRect(rightX - w, topY, w, size * PT + 2.4, 1, 1, "S");
      doc.text(text, rightX - w + 2, topY + 1.2, { baseline: "top" });
    }

    function firstHeader() {
      logo(M.left, y, 13);
      font(20, "bold");
      doc.text(title, M.left + 17, y + 0.6, { baseline: "top" });
      font(9.5, "normal", COLOR.muted);
      doc.text(`Made ${date} in your browser · ${sample ? "from the sample data" : "from a live analysis"}`,
        M.left + 17, y + 9, { baseline: "top" });
      if (sample) sampleBadge(PAGE.w - M.right, y + 1, 9);
      y += 18;
      doc.setDrawColor(...COLOR.green);
      doc.setLineWidth(0.6);
      doc.line(M.left, y, M.left + 24, y);
      doc.setDrawColor(...COLOR.rule);
      doc.setLineWidth(0.25);
      doc.line(M.left + 24, y, PAGE.w - M.right, y);
      y += 6;
    }
    const RUNNING_HEADER = 15;
    function runningHeader() {
      y = M.top;
      logo(M.left, y, 6);
      font(8.5, "bold", COLOR.muted);
      doc.text(title, M.left + 8.5, y + 1.1, { baseline: "top" });
      if (sample) sampleBadge(PAGE.w - M.right, y - 0.2, 7.5);
      y += 9;
      doc.setDrawColor(...COLOR.rule);
      doc.setLineWidth(0.25);
      doc.line(M.left, y, PAGE.w - M.right, y);
      y = M.top + RUNNING_HEADER;
    }
    function newPage() {
      doc.addPage();
      runningHeader();
    }
    const room = () => bottom - y;
    const pageRoom = bottom - (M.top + RUNNING_HEADER); // a later page's room under its header

    // ---------------------------------------------------------------- rows and blocks
    // A row is measured before it is drawn: {h, draw(top)}. A block is rows that stay together.
    const gap = (h) => ({ h, draw() {} });
    /** A row of wrapped lines can split across pages: `split(h)` gives [what fits in h, the rest],
        with at least 2 lines in each part, or null. */
    function splitter(lines, size, extra, make) {
      return (h) => {
        const n = Math.floor((h - extra) / lineH(size));
        return n >= 2 && lines.length - n >= 2 ? [make(lines.slice(0, n), true), make(lines.slice(n), false)] : null;
      };
    }
    function textRow(text, size, style, color, indent, after) {
      const lines = wrap(text, size, style, WIDTH - (indent || 0));
      const space = after == null ? 1.2 : after;
      const make = (part) => ({ h: part.length * lineH(size) + space, split: splitter(part, size, space, make), draw(top) {
        font(size, style, color);
        doc.text(part, M.left + (indent || 0), top, { baseline: "top", lineHeightFactor: LEAD });
      } });
      return make(lines);
    }
    /** "LABEL   text that wraps in its own column" */
    function fieldRow(name, text, o) {
      const opt = o || {};
      const col = opt.col || 24;
      const size = opt.size || 9.5;
      const lines = wrap(text, size, opt.style, WIDTH - col);
      const make = (part, first) => ({ h: Math.max(part.length * lineH(size), opt.sub ? 7.6 : 0) + 1.4,
        split: splitter(part, size, 1.4, (p, f) => make(p, first && f)), draw(top) {
        if (!first) return drawLines(top); // the rest of a split row: no label again
        if (name) {
          font(7.5, "bold", opt.labelColor || COLOR.green);
          doc.text(name.toUpperCase(), M.left, top + 0.5, { baseline: "top", charSpace: 0.2 });
        }
        if (opt.sub) { // a second, smaller label under the first: "accepted"
          font(7, "normal", COLOR.muted);
          doc.text(opt.sub, M.left, top + 4.3, { baseline: "top" });
        }
        return drawLines(top);
        function drawLines(t) {
          font(size, opt.style, opt.color);
          doc.text(part, M.left + col, t, { baseline: "top", lineHeightFactor: LEAD });
        }
      } });
      return make(lines, true);
    }
    function sectionRow(text) {
      return { h: 12, draw(top) {
        font(13, "bold");
        doc.text(text, M.left, top + 2, { baseline: "top" });
        doc.setDrawColor(...COLOR.green);
        doc.setLineWidth(0.6);
        doc.line(M.left, top + 9, M.left + 10, top + 9);
      } };
    }
    function ruleRow() {
      return { h: 4.5, draw(top) {
        doc.setDrawColor(...COLOR.rule);
        doc.setLineWidth(0.2);
        doc.line(M.left, top + 1.5, PAGE.w - M.right, top + 1.5);
      } };
    }
    const heightOf = (rows) => rows.reduce((h, r) => h + r.h, 0);
    /** Several blocks that belong together (a job's bullets): all on a new page if they would fit
        there but not in the room left here. */
    function together(blocks) {
      const h = blocks.reduce((t, b) => t + heightOf(b), 0);
      if (h > room() && h <= pageRoom) newPage();
    }

    /** Draws rows together: on this page if they fit, else on a new one. A block taller than a
        page flows row by row, but its first `keep` rows (a heading and what follows) stay together. */
    function block(rows, keep) {
      const h = heightOf(rows);
      if (h > room() && h <= pageRoom) newPage();
      const head = Math.min(keep || 2, rows.length);
      if (heightOf(rows.slice(0, head)) > room()) newPage();
      rows.forEach(place);
    }
    /** One row where it fits: split at a line if it is long, else moved to a new page. */
    function place(r) {
      let row = r;
      while (row.h > room()) {
        const parts = row.split && row.split(room());
        if (parts) {
          parts[0].draw(y);
          newPage();
          row = parts[1];
        } else if (y > M.top + RUNNING_HEADER + 0.01) {
          newPage();
        } else {
          break; // taller than a whole page and cannot split: drawn as it is
        }
      }
      row.draw(y);
      y += row.h;
    }

    // ---------------------------------------------------------------- content
    const matches = data.matches;
    const rank = SS.ranks(matches);
    const label = (m) => (SS.isYours(m) ? "Your job" : `#${rank[matches.indexOf(m)]}`);
    const gaps = SS.roadmap(matches);

    firstHeader();

    // 1. Summary
    const best = matches.reduce((a, m) => (!a || m.score > a.score ? m : a), null);
    const sampled = matches.filter((m) => !SS.isYours(m)).length;
    const avg = matches.length ? Math.round(matches.reduce((t, m) => t + m.score, 0) / matches.length) : 0;
    const summary = [sectionRow("Summary"),
      textRow(sample
        ? "Made from the sample data: a fictional resume ranked against SkillScan's sample job postings (fictional " +
          "companies). Scan your own resume for a report of yours."
        : "Made from your latest scan, ranked against SkillScan's sample job postings (fictional companies, not live " +
          "listings). It leaves out your resume's full text.",
      9.5, "normal", sample ? COLOR.amber : COLOR.muted, 0, 3)];
    if (best) {
      summary.push(fieldRow("Best match", `${best.title}, ${best.company}: ${best.score} / 100 (${SS.verdict(best.score)})` +
        (SS.isYours(best) ? ", your pasted job" : ""), { col: 34, style: "bold" }));
    }
    summary.push(
      fieldRow("Jobs analysed", matches.length ? `${sampled} sample ${sampled === 1 ? "job" : "jobs"}` +
        `${sampled < matches.length ? " and your pasted job" : ""} (average score ${avg})` : "0", { col: 34 }),
      fieldRow("Top skill gaps", gaps.length
        ? gaps.slice(0, TOP_GAPS).map((g) => `${clean(g.skill)} (${g.jobs.length} of ${matches.length} jobs)`).join(", ")
        : "none across these jobs", { col: 34 }),
      fieldRow("Skills found", joined(data.resume_skills), { col: 34 }));
    if (data.learning_skills && data.learning_skills.length) {
      summary.push(fieldRow("Still learning", `${joined(data.learning_skills)} (counted half)`, { col: 34 }));
    }
    SS.noticesFor(state).forEach((n) => summary.push(fieldRow("Note", n.message, { col: 34, color: COLOR.muted })));
    block(summary, 3);
    y += 5;

    // 2. Top jobs: your pasted job (if any) and the best ranked ones.
    const top = matches.filter((m) => SS.isYours(m)).concat(matches.filter((m) => !SS.isYours(m)).slice(0, TOP_JOBS));
    const ranked = top.filter((m) => !SS.isYours(m)).length;
    const jobsTitle = top.some(SS.isYours) ? `Your job and the top ${ranked} jobs` : `Top ${ranked} jobs`;
    const jobBlocks = top.map((m) => {
      const titleLines = wrap(`${label(m)}  ${m.title}`, 11.5, "bold", WIDTH - 28);
      const rows = [{ h: titleLines.length * lineH(11.5) + 0.6, draw(t) {
        font(11.5, "bold");
        doc.text(titleLines, M.left, t, { baseline: "top", lineHeightFactor: LEAD });
        font(16, "bold", scoreColor(m.score));
        const score = String(m.score);
        doc.text(score, PAGE.w - M.right - 9 - doc.getTextWidth(score), t - 1, { baseline: "top" });
        font(8, "normal", COLOR.faint);
        doc.text("/ 100", PAGE.w - M.right - 8, t + 1.6, { baseline: "top" });
      } },
      textRow(`${m.company} · ${SS.verdict(m.score)}`, 9, "normal", COLOR.muted, 0, 2.2),
      fieldRow("Matched", joined(m.matched_skills)),
      fieldRow("Partial", m.partial_skills.length
        ? m.partial_skills.map((p) => `${clean(p.skill)} (${p.basis === "learning" ? "still learning" : `via ${clean(p.via)}`})`).join(", ")
        : "none", { labelColor: COLOR.amber }),
      fieldRow("Missing", m.missing_skills.length
        ? m.missing_skills.map((g) => `${clean(g.skill)} (${g.importance})`).join(", ") : "none", { labelColor: COLOR.red })];
      const important = m.missing_skills.filter((g) => g.importance === "high");
      if (important.length) {
        rows.push(gap(0.8), textRow("To close the important gaps", 8.5, "bold", COLOR.text, 0, 0.8));
        important.forEach((g) => rows.push(textRow(`• ${g.skill}: ${g.suggestion || "learn it with a small project you can show."}`,
          9, "normal", COLOR.muted, 3, 0.8)));
      }
      rows.push(ruleRow());
      return rows;
    });
    if (jobBlocks.length) {
      block([sectionRow(jobsTitle), ...jobBlocks[0]], 4); // the section's title stays with its first job
      jobBlocks.slice(1).forEach((rows) => block(rows, 3));
    } else {
      block([sectionRow("Top jobs"), textRow("No job was scored.", 9.5, "normal", COLOR.muted)], 2);
    }
    y += 4;

    // 3. Tailored bullets, only for jobs whose bullets were tailored in this tab.
    const tailored = matches.filter((m) => state.tailored && state.tailored[m.job_id] && state.tailored[m.job_id].length);
    const intro = [sectionRow("Tailored bullets"), textRow(tailored.length
      ? "Your own lines reworded for a job. Compare each suggestion with the original before you use it."
      : "No bullets were tailored in this session. Press \"Tailor my bullets\" on a job to add them here.",
    9.5, "normal", COLOR.muted, 0, 3)];
    if (!tailored.length) block(intro, 2);
    tailored.forEach((m, k) => {
      const head = textRow(`${label(m)}  ${m.title}, ${m.company}`, 10.5, "bold", COLOR.text, 0, 1.6);
      const blocks = state.tailored[m.job_id].map((b, j) => {
        const choice = decisions[`${m.job_id}:${j}`];
        const rows = b.suggested === b.original
          ? [fieldRow(b.status === "relevant" ? "Relevant" : "As written", b.original),
            fieldRow("", b.reason || "", { color: COLOR.muted, size: 8.5 })]
          : [fieldRow("Original", b.original, { color: COLOR.muted, labelColor: COLOR.faint }),
            fieldRow("Suggested", b.suggested, { style: "bold", sub: choice && `you ${choice} it` })];
        rows.push(gap(1.6));
        return rows;
      });
      blocks[0] = [...(k === 0 ? intro : []), head, ...blocks[0]];
      blocks.push([ruleRow()]);
      together(blocks); // the job's bullets on one page when they fit on one
      blocks.forEach((rows, j) => block(rows, j === 0 ? (k === 0 ? intro.length : 0) + 3 : 2));
    });
    y += 4;

    // 4. Roadmap: the missing skills most jobs need, as a table.
    const COLS = [{ x: 0, w: 40 }, { x: 42, w: 16 }, { x: 60, w: 24 }, { x: 86, w: WIDTH - 86 }];
    const tableHead = { h: 6, draw(t) {
      font(7.5, "bold", COLOR.green);
      ["SKILL", "JOBS", "IMPORTANCE", "HOW TO START"].forEach((h, i) =>
        doc.text(h, M.left + COLS[i].x, t, { baseline: "top", charSpace: 0.2 }));
      doc.setDrawColor(...COLOR.green);
      doc.setLineWidth(0.3);
      doc.line(M.left, t + 4.4, PAGE.w - M.right, t + 4.4);
    } };
    const items = gaps.slice(0, ROADMAP_ROWS).map((g, i) => {
      const cells = [wrap(`${i + 1}. ${g.skill}`, 9.5, "bold", COLS[0].w), wrap(`${g.jobs.length} of ${matches.length}`, 9, "normal", COLS[1].w),
        wrap(g.top, 9, "normal", COLS[2].w), wrap(g.suggestion || "Build a small project that uses it.", 9, "normal", COLS[3].w)];
      const lines = Math.max(...cells.map((c) => c.length));
      return { h: lines * lineH(9.5) + 3, draw(t) {
        cells.forEach((c, k) => {
          font(k === 0 ? 9.5 : 9, k === 0 ? "bold" : "normal", k === 0 ? COLOR.text : k === 2 && g.top === "high" ? COLOR.red : COLOR.muted);
          doc.text(c, M.left + COLS[k].x, t + 1.2, { baseline: "top", lineHeightFactor: LEAD });
        });
        doc.setDrawColor(...COLOR.rule);
        doc.setLineWidth(0.2);
        doc.line(M.left, t + lines * lineH(9.5) + 2.6, PAGE.w - M.right, t + lines * lineH(9.5) + 2.6);
      } };
    });
    const roadIntro = [sectionRow("Roadmap: skills to learn"), textRow(gaps.length
      ? `The missing skills most of these ${matches.length} jobs need, then by importance` +
        (gaps.length > ROADMAP_ROWS ? ` (the first ${ROADMAP_ROWS} of ${gaps.length}).` : ".")
      : "No missing skills across these jobs.", 9.5, "normal", COLOR.muted, 0, 3)];
    if (items.length) {
      block([...roadIntro, tableHead, items[0]], roadIntro.length + 2);
      items.slice(1).forEach((row) => {
        if (row.h > room()) { newPage(); tableHead.draw(y); y += tableHead.h; } // the heading again on a new page
        row.draw(y);
        y += row.h;
      });
    } else {
      block(roadIntro, 2);
    }

    // Footer on every page, now that the page count is known.
    const pages = doc.getNumberOfPages();
    const host = site.replace(/^https?:\/\//, "");
    for (let p = 1; p <= pages; p += 1) {
      doc.setPage(p);
      const fy = PAGE.h - M.bottom + 8;
      doc.setDrawColor(...COLOR.rule);
      doc.setLineWidth(0.25);
      doc.line(M.left, fy - 3, PAGE.w - M.right, fy - 3);
      font(7.5, "normal", COLOR.green);
      doc.textWithLink(host, M.left, fy, { url: site, baseline: "top" });
      const hostW = doc.getTextWidth(host);
      font(7.5, "normal", COLOR.faint);
      doc.text(` · ${date}`, M.left + hostW, fy, { baseline: "top" });
      doc.text(DISCLAIMER, PAGE.w / 2 + 6, fy, { baseline: "top", align: "center" });
      doc.text(`Page ${p} of ${pages}`, PAGE.w - M.right, fy, { baseline: "top", align: "right" });
    }
    return doc;
  }

  // ---------------------------------------------------------------- loading, on the first click

  let libAsked = null;
  let fontsAsked = null;

  /** jsPDF, loaded once from vendor/ by a script tag (a static file; nothing is sent). */
  function loadLib() {
    libAsked = libAsked || new Promise((resolve, reject) => {
      if (window.jspdf && window.jspdf.jsPDF) { resolve(window.jspdf.jsPDF); return; }
      const script = document.createElement("script");
      script.src = LIB_SRC;
      script.async = true;
      script.onload = () => (window.jspdf && window.jspdf.jsPDF
        ? resolve(window.jspdf.jsPDF) : reject(new Error("the PDF library did not start")));
      script.onerror = () => { script.remove(); reject(new Error("the PDF library could not be loaded")); };
      document.head.append(script);
    }).catch((e) => { libAsked = null; throw e; });
    return libAsked;
  }

  function base64(buffer) {
    const bytes = new Uint8Array(buffer);
    let out = "";
    for (let i = 0; i < bytes.length; i += 0x8000) out += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    return btoa(out);
  }
  /** The font files as base64, fetched once (static files; kept in memory only). */
  function loadFonts() {
    fontsAsked = fontsAsked || Promise.all([FONT_FILES.normal, FONT_FILES.bold].map((src) =>
      fetch(src).then((res) => {
        if (!res.ok) throw new Error("the PDF font could not be loaded");
        return res.arrayBuffer();
      }).then(base64)))
      .then(([normal, bold]) => ({ normal, bold }))
      .catch((e) => { fontsAsked = null; throw e; });
    return fontsAsked;
  }

  /** Resolves after the browser has painted, so "Preparing PDF..." shows before the build runs. */
  function painted() {
    return new Promise((resolve) => requestAnimationFrame(() => setTimeout(resolve, 0)));
  }

  function download(state) {
    return Promise.all([loadLib(), loadFonts(), painted()]).then(([jsPDF, fonts]) => {
      const now = new Date();
      const doc = makePdf(jsPDF, fonts, state, { now, site: siteLink(window.location) });
      const url = URL.createObjectURL(doc.output("blob"));
      const a = window.SS.el("a", { href: url, download: fileName(now), class: "hidden" });
      document.body.append(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 0);
    });
  }

  /** The "Download PDF" button for a page, with its own status and error line. */
  function reportButton(state) {
    const { el } = window.SS;
    const TEXT = "Download PDF";
    const button = el("button", { class: "btn ghost report-btn", type: "button", text: TEXT,
      title: "Saves a PDF report made in your browser. Nothing is sent anywhere." });
    const status = el("span", { class: "sr-only", role: "status", "aria-live": "polite" });
    const problem = el("div", { class: "report-error hidden", role: "alert" });

    function run() {
      if (button.disabled) return;
      button.disabled = true;
      button.setAttribute("aria-busy", "true");
      button.textContent = "Preparing PDF...";
      status.textContent = "Preparing PDF...";
      problem.classList.add("hidden");
      download(state).then(() => {
        status.textContent = "PDF downloaded.";
      }, (e) => {
        status.textContent = "";
        problem.replaceChildren(
          el("p", { text: `✗ Could not make the PDF: ${(e && e.message) || "something went wrong"}. Nothing was sent anywhere.` }),
          el("button", { class: "mini primary", type: "button", text: "Retry", onclick: run }));
        problem.classList.remove("hidden");
      }).finally(() => {
        button.disabled = false;
        button.removeAttribute("aria-busy");
        button.textContent = TEXT;
      });
    }
    button.addEventListener("click", run);
    return el("span", { class: "report-action" }, [button, status, problem]);
  }

  window.SS = Object.assign(window.SS || {}, { makePdf, reportFileName: fileName, reportButton });
})();
