"""Skills taxonomy: name normalization and a keyword fallback matcher.

The taxonomy lives in backend/data/skills.json as
[{"name": canonical, "aliases": [...], "strict": optional bool}].
"""
import json
import re
from functools import lru_cache
from pathlib import Path

TAXONOMY_PATH = Path(__file__).resolve().parent / "data" / "skills.json"


def _key(name: str) -> str:
    return re.sub(r"\s+", " ", name).strip().casefold()


@lru_cache(maxsize=1)
def load_taxonomy() -> tuple[dict, ...]:
    return tuple(json.loads(TAXONOMY_PATH.read_text(encoding="utf-8")))


@lru_cache(maxsize=1)
def _alias_map() -> dict[str, str]:
    """casefolded name or alias -> canonical name."""
    out: dict[str, str] = {}
    for e in load_taxonomy():
        for term in [e["name"], *e["aliases"]]:
            out[_key(term)] = e["name"]
    return out


def normalize_skill(name: str) -> str:
    """Canonical spelling for known skills ('pytorch' -> 'PyTorch'); tidy whitespace otherwise."""
    cleaned = re.sub(r"\s+", " ", name).strip()
    return _alias_map().get(_key(cleaned), cleaned)


def normalize_skills(names: list[str]) -> list[str]:
    """Normalize, drop empties, and dedupe (case-insensitive), keeping first-seen order."""
    seen: set[str] = set()
    out: list[str] = []
    for n in names:
        s = normalize_skill(n)
        if s and _key(s) not in seen:
            seen.add(_key(s))
            out.append(s)
    return out


def _pattern(term: str, flags: int = 0) -> re.Pattern:
    # Boundaries that treat + and # as word characters so "C" does not match inside "C++".
    return re.compile(rf"(?<![\w+#.]){re.escape(term)}(?![\w+#])", flags)


@lru_cache(maxsize=1)
def _matchers() -> tuple[tuple[str, re.Pattern], ...]:
    """(canonical, pattern) pairs for the fallback matcher."""
    out = []
    for e in load_taxonomy():
        name = e["name"]
        if e.get("strict"):  # common English words / single letters: exact case, name only
            out.append((name, _pattern(name)))
            continue
        for term in [name, *e["aliases"]]:
            if len(term) <= 2:  # "js", "ml": only match the upper-case form
                out.append((name, _pattern(term.upper())))
            else:
                out.append((name, _pattern(term, re.IGNORECASE)))
    return tuple(out)


def match_skills(text: str) -> list[str]:
    """Keyword fallback: canonical taxonomy skills mentioned in `text`, in order of first mention."""
    found: dict[str, int] = {}
    for name, pat in _matchers():
        m = pat.search(text)
        if m and (name not in found or m.start() < found[name]):
            found[name] = m.start()
    return sorted(found, key=found.get)
