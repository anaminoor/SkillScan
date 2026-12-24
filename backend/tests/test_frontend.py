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


def test_about_page_evaluation_matches_the_readme():
    readme = _source(config.ROOT / "README.md")
    table = readme.split("### Results (means over 12 resumes)", 1)[1].split("\n\n", 2)[1]
    rows = [line for line in table.splitlines() if re.match(r"\| \S", line) and not line.startswith("| Method")]
    about = _source(FRONTEND / "js" / "pages" / "about.js")
    ours = re.findall(r'\["[^"]+", "([\d.]+)", "([\d.]+)", "([\d.]+)", "([\d.]+)"', about)
    theirs = [tuple(re.sub(r"\*", "", c).strip() for c in row.strip("|").split("|")[1:5]) for row in rows]
    assert ours == theirs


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
    assert 'const SCAN_TIME = "<1s";' in home
    assert "takes under a second" in (config.ROOT / "README.md").read_text(encoding="utf-8")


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
