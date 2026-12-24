"""Static checks on the frontend: results stay in memory, the DOM is built without HTML strings,
every module is loaded, and the About page's evaluation numbers match the README."""
import re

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
