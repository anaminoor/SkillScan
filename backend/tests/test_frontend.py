"""Static checks on the frontend: results stay in memory, the DOM is built without HTML strings,
every module is loaded, and the About page's evaluation numbers match the README."""
import re
import shutil

import pytest

from backend import config

FRONTEND = config.FRONTEND_DIR
SCRIPTS = sorted((FRONTEND / "js").rglob("*.js"))


def _source(path) -> str:
    return path.read_text(encoding="utf-8")


def _code(path) -> str:
    """The script without its comments (which may name what the code must not do)."""
    text = re.sub(r"/\*.*?\*/", "", _source(path), flags=re.S)
    return re.sub(r"(^|\s)//.*$", "", text, flags=re.M)


def test_results_are_never_put_in_browser_storage():
    for path in SCRIPTS:
        found = re.findall(r"\b(localStorage|sessionStorage|indexedDB|document\.cookie|caches\.open)\b", _code(path))
        assert not found, (path.name, found)


def test_pages_build_the_dom_without_html_strings():
    for path in SCRIPTS:
        found = re.findall(r"\.(innerHTML|outerHTML|insertAdjacentHTML)\b|document\.write\(", _code(path))
        assert not found, (path.name, found)


def test_index_loads_every_script_and_stylesheet():
    html = _source(FRONTEND / "index.html")
    loaded = set(re.findall(r'<script src="(js/[^"]+)"', html))
    assert loaded == {p.relative_to(FRONTEND).as_posix() for p in SCRIPTS}
    styles = set(re.findall(r'<link rel="stylesheet" href="(css/[^"]+)"', html))
    assert styles == {p.relative_to(FRONTEND).as_posix() for p in (FRONTEND / "css").glob("*.css")}


def test_every_page_registers_a_route():
    routes = set()
    for path in (FRONTEND / "js" / "pages").glob("*.js"):
        routes |= set(re.findall(r'router\.add\("([^"]+)"', _source(path)))
    assert routes == {"/", "/scan", "/results", "/job/:id", "/roadmap", "/jobs", "/about"}
    assert "router.fallback(" in _source(FRONTEND / "js" / "pages" / "notfound.js")


def test_the_logo_is_served_from_assets():
    shell = _source(FRONTEND / "js" / "shell.js")
    for name in ("logo-full.svg", "logo-mark.svg"):
        assert f"assets/{name}" in shell
        assert (FRONTEND / "assets" / name).is_file()


def _table_rows(text, heading):
    """The numbers of each row in the Markdown table right under `heading`."""
    table = text.split(heading, 1)[1].split("\n\n", 2)[1]
    rows = [line for line in table.splitlines() if re.match(r"\| \S", line) and not line.startswith("| Method")]
    return [tuple(re.sub(r"\*", "", c).strip() for c in row.strip("|").split("|")[1:5]) for row in rows]


def test_about_page_evaluation_matches_the_readme_and_the_full_results():
    readme = _table_rows(_source(config.ROOT / "README.md"), "### Ranking (means over 12 labeled resumes)")
    about = _source(FRONTEND / "js" / "pages" / "about.js")
    ours = re.findall(r'\["[^"]+", "([\d.]+)", "([\d.]+)", "([\d.]+)", "([\d.]+)"', about)
    assert ours == readme and len(readme) == 4
    # Each short row is one of the measured runs in docs/evaluation.md, the last one the app now.
    full = _table_rows(_source(config.ROOT / "docs" / "evaluation.md"), "## Results (means over 12 resumes)")
    assert all(row in full for row in readme) and readme[-1] == full[-1]


def test_the_live_radar_handles_every_stage_the_server_sends():
    sent = set()
    for name in ("analyzer.py", "pipeline.py", "main.py"):
        source = (config.ROOT / "backend" / name).read_text(encoding="utf-8")
        sent |= set(re.findall(r'step\(f?"[^"]*",\s*"(\w+)"', source))
        sent |= set(re.findall(r'"stage":\s*"(\w+)"', source))
    assert sent == {"parse", "skills", "jobs", "analyze", "pasted"}
    radar = _code(FRONTEND / "js" / "scanradar.js")
    handled = set(re.findall(r'case "(\w+)":', radar))
    assert sent <= handled, sent - handled


def test_every_stylesheet_with_animations_stops_them_for_reduced_motion():
    for path in (FRONTEND / "css").glob("*.css"):
        css = _source(path)
        if re.search(r"\banimation\s*:", css):
            assert "prefers-reduced-motion: reduce" in css, path.name


def test_privacy_notices_name_the_provider_from_the_server_never_a_hardcoded_one():
    for name in ("pages/home.js", "pages/about.js", "upload.js"):
        assert "providerNote(" in _code(FRONTEND / "js" / name), name
    for path in SCRIPTS:
        for provider in ("Groq", "Gemini", "Claude"):
            assert provider not in _code(path), (path.name, provider)


def test_tailoring_sends_only_what_the_rewrite_api_accepts():
    """The button's request carries one job's bullets and nothing else from the resume."""
    from backend.schemas import BulletIn, RewriteRequest

    api = _code(FRONTEND / "js" / "api.js")
    body = re.search(r"/api/rewrite\".*?body: JSON\.stringify\(\{ (.*?) \}\)", api, re.S).group(1)
    assert [k.split(":")[0].strip() for k in body.split(", ")] == list(RewriteRequest.model_fields)
    sent = re.search(r"\.map\(\(b\) => \(\{ (.*?) \}\)\)", api).group(1)
    assert [k.split(":")[0].strip() for k in sent.split(", ")] == list(BulletIn.model_fields)
    assert "resume_text" not in api
    assert "SS.rewrite(m)" in _code(FRONTEND / "js" / "bullets.js")


def test_the_page_has_no_labels_for_scan_notices_the_server_no_longer_sends():
    for path in SCRIPTS:
        for gone in ("skills_by_keyword", "rewrites_unavailable", "fallback_model"):
            assert gone not in _code(path), (path.name, gone)


def test_scroll_entrances_hide_content_only_while_motion_js_runs():
    """Content waiting for its entrance is hidden only under html.motion-on, which motion.js adds
    only when motion is allowed: with no script, or reduced motion, everything shows."""
    css = _source(FRONTEND / "css" / "motion.css")
    for rule in re.findall(r"([^{}]*\[data-reveal[^{}]*)\{([^}]*)\}", css):
        selector, body = rule
        if "opacity: 0" in body or "scaleX(0)" in body:
            assert ".motion-on" in selector, selector.strip()
    motion = _code(FRONTEND / "js" / "motion.js")
    assert 'html.classList.add("motion-on")' in motion
    assert re.search(r"const motionOn = \(\) => !REDUCE\.matches && \"IntersectionObserver\" in window", motion)
    assert "if (!motionOn()) return;" in motion
    # Never `visibility` or `display`: hidden content stays readable and focusable.
    assert not re.search(r"\.motion-on[^{]*\{[^}]*(visibility\s*:\s*hidden|display\s*:\s*none)", css)


def test_hover_effects_are_for_fine_pointers_with_the_same_highlight_on_keyboard_focus():
    css = _source(FRONTEND / "css" / "motion.css")
    assert "@media (hover: hover) and (pointer: fine)" in css
    assert ".btn:focus-visible:not(:disabled)::after" in css
    assert ".nav-links a:focus-visible::after" in css


def test_forms_errors_and_the_live_log_have_no_scroll_entrances():
    scan = _source(FRONTEND / "js" / "pages" / "scan.js")
    assert "data-reveal" not in scan
    for name in ("upload.js", "scanradar.js", "bullets.js", "shell.js"):
        assert "data-reveal" not in _source(FRONTEND / "js" / name), name


def test_counted_and_decoded_text_gives_screen_readers_the_final_value():
    dom = _code(FRONTEND / "js" / "dom.js")
    assert re.search(r'el\("span", \{ class: "sr-only", text \}\),\s*el\("span", \{ class: "count-shown", "aria-hidden": "true", text,', dom)
    motion = _code(FRONTEND / "js" / "motion.js")
    assert re.search(r'el\("span", \{ class: "sr-only", text: final \}\)', motion)
    assert 'const shown = el("span", { "aria-hidden": "true" });' in motion


# ---------- Home (DESIGN.md, Motion, Home) ----------

def _js_function(path, name):
    match = re.search(rf"  function {name}\(.*?\n  \}}\n", _source(path), flags=re.S)
    assert match, name
    return match.group(0)


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node to run the browser's scoring")
def test_try_it_scores_every_skill_combination_as_the_analyzer_does():
    import itertools
    import json
    import subprocess

    from backend import analyzer
    from backend.schemas import RequiredSkill

    tryit = _source(FRONTEND / "js" / "tryit.js")
    chips = json.loads(re.search(r"const SKILLS = (\[.*?\]);", tryit).group(1))
    job_ids = json.loads(re.search(r"const JOBS = (\[.*?\]);", tryit).group(1))
    weights = re.search(r"const WEIGHTS = (\{[^}]*\});", _source(FRONTEND / "js" / "match.js")).group(1)
    mock = {m["job_id"]: m for m in json.loads((config.ROOT / "mock_data.json").read_text(encoding="utf-8"))["matches"]}
    assert len(chips) == 8 and len(job_ids) == 3 and all(j in mock for j in job_ids)

    cases = [(j, list(sub)) for k in range(len(chips) + 1) for sub in itertools.combinations(chips, k) for j in job_ids]
    program = (f"const WEIGHTS = {weights};\n" + _js_function(FRONTEND / "js" / "tryit.js", "score") +
               "const cases = JSON.parse(require('fs').readFileSync(0, 'utf8'));\n"
               "console.log(JSON.stringify(cases.map(([req, have]) => score(req, new Set(have.map((s) => s.toLowerCase()))))));")
    payload = json.dumps([[mock[j]["required_skills"], have] for j, have in cases])
    ran = subprocess.run(["node", "-e", program], input=payload, capture_output=True, text=True, timeout=60, check=True)
    browser = json.loads(ran.stdout)

    for (job_id, have), got in zip(cases, browser):
        required = [RequiredSkill(**r) for r in mock[job_id]["required_skills"]]
        assert got == analyzer.score_skills(required, have).score, (job_id, have)


def test_the_bullet_slider_example_passes_the_never_invent_check():
    from backend import rewriter

    home = _source(FRONTEND / "js" / "pages" / "home.js")
    before = re.search(r'const BEFORE = "([^"]+)";', home).group(1)
    after = re.search(r'const AFTER = "([^"]+)";', home).group(1)
    assert before != after
    assert rewriter.check_rewrite(before, after) == []


def test_home_stats_read_counts_from_the_app_and_scan_time_from_the_readme():
    home = _code(FRONTEND / "js" / "pages" / "home.js")
    assert "loadJobs()" in home and "data.count" in home and "required_skills" in home
    assert not re.search(r'text: "\d{2,}"', home)  # no counts written in
    # The live site's time, as measured there and stated in the README.
    assert 'const SCAN_TIME = "2–8s";' in home
    readme = (config.ROOT / "README.md").read_text(encoding="utf-8")
    assert "takes 2–8 seconds on the live site" in readme and "under a second" not in home


def test_boot_intro_runs_on_every_page_for_about_a_second_and_a_half():
    boot = _code(FRONTEND / "js" / "boot.js")
    assert "onHome" not in boot and "if (reducedMotion()) return;" in boot
    ms = {k: int(v) for k, v in re.findall(r"const (\w+_MS) = (\d+);", boot)}
    assert 1300 <= ms["FADE_AT_MS"] + ms["FADE_MS"] <= 1700
    # The lines are typed before the logo starts, and the logo has landed before the fade.
    typed = ms["TYPE_START_MS"] + sum(len(t) * ms["TYPE_MS"] + ms["LINE_GAP_MS"]
                                      for t in re.findall(r'"([^"]+)"', boot.split("const LINES = [")[1].split("]")[0]))
    assert typed <= ms["LOGO_AT_MS"] + 50
    letters = 250 + 8 * 35 + 200  # the last of the 9 letters: delay + animation (motion.css)
    assert ms["LOGO_AT_MS"] + letters <= ms["FADE_AT_MS"]
    assert '"keydown", skip' in boot and '"pointerdown", skip' in boot
    assert ".boot { display: none; }" in _source(FRONTEND / "css" / "motion.css")  # reduced motion


def test_home_headline_shows_at_once_and_hero_work_pauses():
    assert ".page.home { animation: none; }" in _source(FRONTEND / "css" / "home.css")
    hero = _code(FRONTEND / "js" / "hero.js")
    assert "IntersectionObserver" in hero and "visibilitychange" in hero
    assert "!REDUCE.matches" in hero and "if (!frame && visible && moving() && !document.hidden)" in hero


def test_the_logo_sweeps_on_every_page_from_the_shared_header():
    shell = _code(FRONTEND / "js" / "shell.js")
    assert "logoSweep(brand);" in shell
    assert "logo-sweep" not in _code(FRONTEND / "js" / "hero.js")
    assert ".logo-sweep { display: none; }" in _source(FRONTEND / "css" / "motion.css")  # off for reduced motion


def test_the_skills_stat_says_what_it_counts():
    home = _code(FRONTEND / "js" / "pages" / "home.js")
    assert '"Skills these jobs ask for"' in home
    assert "Skills recognised" not in home


def test_the_slider_swaps_whole_words():
    home = _code(FRONTEND / "js" / "pages" / "home.js")
    assert "...words(BEFORE)" in home and "...words(AFTER)" in home
    assert 'isBefore ? right > x - GAP : left < x + GAP' in home
    assert "clip-path" not in re.search(r"\.ba-text \{[^}]*\}", _source(FRONTEND / "css" / "home.css")).group(0)


def test_job_page_jumps_to_the_rewriter_without_tailoring_and_only_with_bullets():
    job = _code(FRONTEND / "js" / "pages" / "job.js")
    jump = job.split("function jumpButton")[1].split("function render")[0]
    assert '"Tailor my bullets ↓"' in jump and "scrollIntoView" in jump and ".focus(" in jump
    assert "button.tailor:not([disabled])" in jump and ".click(" not in jump and "rewrite" not in jump
    assert "reducedMotion() ? \"auto\" : \"smooth\"" in jump
    assert "...(hasBullets ? [jumpButton(bulletsPanel)] : [])" in job
    assert 'id: "bullet-rewriter", tabindex: "-1"' in job


def test_a_slow_scan_offers_the_sample_and_drops_the_scan_for_it():
    upload = _code(FRONTEND / "js" / "upload.js")
    assert "const SLOW_AFTER_MS = 5000;" in upload
    assert "The free server is slow" in upload and '"Try sample data", onclick: dropForSample' in upload
    drop = upload.split("function dropForSample")[1].split("\n    }")[0]
    assert "scanId += 1" in drop and "useSample()" in drop
    start = upload.split("async function start()")[1].split("async function useSample")[0]
    # A dropped scan's steps, result and error are all ignored, and the note goes away with it.
    assert start.count("if (!current()) return") >= 2 and "if (current()) log.notice" in start
    assert start.count("hideSlow()") == 2


def test_the_sample_data_shows_example_output_and_never_asks_the_ai():
    bullets = _code(FRONTEND / "js" / "bullets.js")
    assert "state.how.live === false" in bullets
    go = bullets.split("function go()")[1].split("function tailorNow")[0]
    assert go.index("if (sample)") < go.index("provider.then")  # decided before any request
    assert "saved.sample.jobs" in bullets and '"Example output: rewrites of the fictional sample' in bullets
    assert '"ALREADY RELEVANT"' in bullets.split("function example")[1]


def test_about_says_which_numbers_are_live_and_which_are_from_the_laptop():
    about = _code(FRONTEND / "js" / "pages" / "about.js")
    assert "Where the numbers come from" in about and "measured on the live site" in about
    assert "developer's laptop" in about


# ---------- Download PDF (DESIGN.md, Download report) ----------

VENDOR = FRONTEND / "vendor"
PDF_HARNESS = r"""
const fs = require("fs"), path = require("path"), vm = require("vm");
const front = process.argv[1];
const F = (p) => path.join(front, p);
const { jsPDF } = require(F("vendor/jspdf.umd.min.js"));
global.window = { SS: { el() {}, tag() {}, PASTED_JOB_ID: "pasted" } };
for (const f of ["js/match.js", "js/report.js"]) vm.runInThisContext(fs.readFileSync(F(f), "utf8"), { filename: f });
const fonts = { normal: fs.readFileSync(F("vendor/fonts/DejaVuSans.ttf")).toString("base64"),
  bold: fs.readFileSync(F("vendor/fonts/DejaVuSans-Bold.ttf")).toString("base64") };
const { state, out } = JSON.parse(fs.readFileSync(0, "utf8"));
const doc = window.SS.makePdf(jsPDF, fonts, state, { now: new Date(2026, 0, 5) });
fs.writeFileSync(out, Buffer.from(doc.output("arraybuffer")));
console.log(JSON.stringify({ pages: doc.getNumberOfPages(), name: window.SS.reportFileName(new Date(2026, 0, 5)) }));
"""


def _pdf(state, tmp_path):
    """The report as the browser builds it (same jsPDF, font and code, run in Node): its pages' text."""
    import json
    import subprocess

    from pypdf import PdfReader

    out = tmp_path / "report.pdf"
    ran = subprocess.run(["node", "-e", PDF_HARNESS, str(FRONTEND)], input=json.dumps({"state": state, "out": str(out)}),
                         capture_output=True, text=True, encoding="utf-8", timeout=120, check=True)
    info = json.loads(ran.stdout)
    reader = PdfReader(out)
    assert len(reader.pages) == info["pages"]
    assert reader.pages[0].mediabox.width == pytest.approx(595.28, abs=0.1)  # A4: 210 x 297 mm
    assert reader.pages[0].mediabox.height == pytest.approx(841.89, abs=0.1)
    return info, [p.extract_text() for p in reader.pages], reader


def _mock():
    import json
    return json.loads((config.ROOT / "mock_data.json").read_text(encoding="utf-8"))


needs_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs node to build the PDF")


@needs_node
def test_the_sample_pdf_has_every_section_a_footer_and_says_it_is_a_sample(tmp_path):
    data = _mock()
    info, pages, reader = _pdf({"data": data, "how": {"live": False, "jdSent": False}, "decisions": {}, "tailored": {}}, tmp_path)
    assert info["name"] == "SkillScan_Report_2026-01-05.pdf"
    text = "\n".join(pages)
    for heading in ("Summary", "BEST MATCH", "JOBS ANALYSED", "TOP SKILL GAPS", "SKILLS FOUND", "Top 5 jobs",
                    "Tailored bullets", "No bullets were tailored", "Roadmap: skills to learn"):
        assert heading in text, heading
    assert reader.metadata.title == "SkillScan sample report"
    assert "sample job postings" in " ".join(text.split())
    for n, page in enumerate(pages, 1):  # every page: marked as a sample, and the footer
        assert "SAMPLE REPORT" in page
        assert f"Page {n} of {len(pages)}" in page
        assert "Scores are guidance, not hiring decisions." in page
        assert "skillscan-os1h.onrender.com" in page and "2026-01-05" in page
    ranked = sorted(data["matches"], key=lambda m: -m["score"])
    assert all(m["title"] in text for m in ranked[:5]) and ranked[5]["title"] not in text.split("Roadmap")[0]
    assert "To close the important gaps" in text and "Move one project's database from SQLite to PostgreSQL." in text
    # Never the resume itself: its name and headings are not copied.
    assert "ALEX MORGAN" not in text and "Computer Science undergraduate" not in text


@needs_node
def test_the_pdf_shows_accents_arrows_and_tailored_bullets_and_wraps_long_text(tmp_path):
    data = _mock()
    job = data["matches"][1]
    job["title"] = "Ingénieur données → Plateforme (Zürich, Łódź, São Paulo) " * 3
    job["company"] = "Société Ünïcode"
    data["resume_skills"] += ["Анализ данных", "Μηχανική μάθηση", "naïve Bayes"]
    tailored = [{"original": "Built a classifier for José Müller’s lab", "suggested": "Trained a classifier → José Müller’s lab",
                 "status": "tailored", "reason": "r"},
                {"original": "Analysed sales data", "suggested": "Analysed sales data", "status": "relevant", "reason": "Already relevant."}]
    state = {"data": data, "how": {"live": True, "jdSent": False}, "decisions": {f"{job['job_id']}:0": "accepted"},
             "tailored": {job["job_id"]: tailored}}
    _, pages, reader = _pdf(state, tmp_path)
    text = " ".join(" ".join(pages).split())
    for word in ("Ingénieur données → Plateforme", "Zürich, Łódź, São Paulo", "Société Ünïcode", "Анализ данных",
                 "Μηχανική μάθηση", "naïve Bayes", "José Müller’s lab", "Trained a classifier → José Müller’s lab"):
        assert word in text, word
    assert "SAMPLE REPORT" not in text and reader.metadata.title == "SkillScan report"
    bullets = text.split("Tailored bullets")[1].split("Roadmap")[0]
    assert "ORIGINAL Built a classifier" in bullets and "SUGGESTED" in bullets and "you accepted it" in bullets
    assert "RELEVANT Analysed sales data" in bullets
    # Only the tailored job has a bullets block; the scan's own untailored bullets are left out.
    assert all(m["bullets"][0]["original"] not in bullets for m in data["matches"] if m is not job and m["bullets"])


@needs_node
def test_a_job_taller_than_a_page_flows_on_and_short_jobs_never_split(tmp_path):
    data = _mock()
    data["matches"][0]["partial_skills"] = [{"skill": f"Skill {i}", "basis": "related", "via": "Python"} for i in range(400)]
    _, pages, _ = _pdf({"data": data, "how": {"live": True, "jdSent": False}, "decisions": {}, "tailored": {}}, tmp_path)
    assert len(pages) >= 3 and "Skill 399 (via Python)" in "".join(pages)
    for m in data["matches"][1:5]:  # each other job's block is whole on one page
        homes = [i for i, p in enumerate(pages) if m["title"] in p]
        assert homes and all(m["company"] in pages[i] and "MISSING" in pages[i] for i in homes[:1]), m["title"]


def test_the_pdf_library_and_font_are_vendored_with_their_licences():
    lib = _source(VENDOR / "jspdf.umd.min.js")
    assert "jsPDF - PDF Document creation from JavaScript" in lib[:400] and "Version 4.2.1" in lib[:400]
    assert "Permission is hereby granted, free of charge" in _source(VENDOR / "LICENSE-jsPDF.txt")
    assert "Bitstream Vera" in _source(VENDOR / "fonts" / "LICENSE-DejaVu.txt")
    for name in ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf"):
        assert (VENDOR / "fonts" / name).stat().st_size < 250_000  # cut down from about 750 KB
    readme = _source(config.ROOT / "README.md")
    assert "jsPDF 4.2.1 (MIT)" in readme and "DejaVu Sans" in readme


def test_the_pdf_library_loads_only_on_click_and_sends_nothing():
    html = _source(FRONTEND / "index.html")
    assert "jspdf" not in html.lower()  # not loaded with the page
    report = _code(FRONTEND / "js" / "report.js")
    assert 'const LIB_SRC = "vendor/jspdf.umd.min.js";' in report
    assert '"vendor/fonts/DejaVuSans.ttf"' in report and '"vendor/fonts/DejaVuSans-Bold.ttf"' in report
    # Its only requests are those static files: nothing goes to the API, by any means.
    assert re.findall(r"\bfetch\(([^)]*)\)", report) == ["src"]
    assert not re.search(r"XMLHttpRequest|sendBeacon|WebSocket|/api/|\bapi\.", report)
    assert "doc.output(\"blob\")" in report and "URL.revokeObjectURL" in report and ".print(" not in report
    assert "SkillScan_Report_${localDate(now || new Date())}.pdf" in report


def test_the_download_button_says_it_is_working_and_offers_retry():
    report = _code(FRONTEND / "js" / "report.js")
    assert 'const TEXT = "Download PDF";' in report and 'button.textContent = "Preparing PDF...";' in report
    assert 'role: "alert"' in report and 'text: "Retry", onclick: run' in report
    assert "button.disabled = true" in report and 'setAttribute("aria-busy", "true")' in report
    for page in ("results.js", "job.js", "roadmap.js"):
        assert "reportButton(state)" in _code(FRONTEND / "js" / "pages" / page)


def test_the_markdown_report_is_gone():
    for path in SCRIPTS:
        code = _source(path)
        assert "skillscan-report.md" not in code and "text/markdown" not in code, path.name
    for doc in ("README.md", "DESIGN.md"):
        assert "Markdown" not in _source(config.ROOT / doc), doc
    assert "The PDF report is built in your browser" in _code(FRONTEND / "js" / "pages" / "about.js")



# ---------- Honest wording (DESIGN.md, Wording) ----------

TEXTS = [*SCRIPTS, FRONTEND / "index.html", config.ROOT / "README.md", *sorted((config.ROOT / "docs").glob("*.md"))]


def test_the_jobs_are_called_samples_never_real_jobs():
    for path in TEXTS:
        text = _source(path)
        assert not re.search(r"real (job|posting)", text, flags=re.I), path.name
    for path in ("pages/home.js", "upload.js", "pages/results.js", "pages/jobs.js", "pages/about.js", "report.js"):
        assert "sample job postings" in _code(FRONTEND / "js" / path).lower(), path
    assert "**46 sample job postings**" in _source(config.ROOT / "README.md")


def test_a_scan_is_said_to_make_no_llm_call_not_to_use_no_ai():
    for path in TEXTS:
        text = _source(path)
        assert not re.search(r"\bno AI\b|without AI|AI call|AI request|AI provider", text), path.name
    assert "A scan makes no LLM call: a small embedding model on the server reads your resume." in \
        _code(FRONTEND / "js" / "shell.js")
    assert "A scan makes no LLM call" in _source(config.ROOT / "README.md")


def test_the_readme_is_short_and_the_rest_is_in_docs():
    readme = _source(config.ROOT / "README.md")
    assert len(readme.split()) < 700
    for heading in ("## What it does", "## How it works", "## Key results", "## Limitations", "## Quick setup",
                    "## Privacy", "## Built with Claude Code"):
        assert heading in readme, heading
    assert "https://skillscan-os1h.onrender.com" in readme and "(docs/screenshots/home.png)" in readme
    assert "- [x]" not in readme and "Phase " not in readme  # no phase checklist
    for link in re.findall(r"\]\((docs/[^)#]+)", readme):
        assert (config.ROOT / link).is_file(), link
    for doc in ("setup", "how-it-works", "evaluation", "deployment", "privacy"):
        assert f"(docs/{doc}.md)" in readme
    # Links between the docs point at files and headings that exist.
    docs = config.ROOT / "docs"
    for path in docs.glob("*.md"):
        for target, anchor in re.findall(r"\]\(([\w./-]*\.md|)#([\w-]+)\)", _source(path)):
            text = _source(docs / target if target else path)
            slugs = {re.sub(r"[^\w\- ]", "", h).strip().lower().replace(" ", "-") for h in re.findall(r"^#+ (.+)$", text, flags=re.M)}
            assert anchor in slugs, (path.name, target, anchor)



def test_about_links_the_full_evaluation_on_github_in_a_new_tab():
    about = _code(FRONTEND / "js" / "pages" / "about.js")
    assert 'const EVAL_NOTES = "https://github.com/anaminoor/SkillScan/blob/main/docs/evaluation.md";' in about
    assert (config.ROOT / "docs" / "evaluation.md").is_file()
    link = about.split('el("a", { href: EVAL_NOTES', 1)[1].split("]),", 1)[0]
    assert 'target: "_blank", rel: "noopener noreferrer"' in link
    assert "\"The project's evaluation notes\"" in link and "(opens in a new tab)" in link
