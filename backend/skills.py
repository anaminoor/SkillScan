"""Skills taxonomy: name normalization and a keyword fallback matcher.

The taxonomy lives in backend/data/skills.json as a list of
{"name": canonical, "aliases": [...], "exact": optional, "skip": optional}.
"exact" terms are matched in free text only with that capitalisation (they are
also ordinary words, e.g. "Go", "React"). "skip" aliases normalise names but are
never searched for (e.g. "cv" usually means curriculum vitae).
"related" is one-way: having this skill earns partial credit toward the listed
ones (PyTorch toward Deep Learning, not the reverse).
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


@lru_cache(maxsize=1)
def _entries() -> dict[str, dict]:
    return {_key(e["name"]): e for e in load_taxonomy()}


def related_to(name: str) -> list[str]:
    """Skills that having `name` earns partial credit toward."""
    return _entries().get(_key(normalize_skill(name)), {}).get("related", [])


def is_known(name: str) -> bool:
    return _key(name) in _alias_map()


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
    # + and # count as word characters so "C" does not match inside "C++".
    before, after = r"(?<![\w+#.])", r"(?![\w+#])"
    if len(term) == 1:
        # "C" and "R": also reject "R&D", "R & D", "C-level" and initials such as "R. Kumar".
        before = r"(?<![\w+#.&'’-])"
        after = r"(?![\w+#'’-])(?!\s*&)(?!\.[^\S\n]*\w)"
    return re.compile(before + re.escape(term) + after, flags)


@lru_cache(maxsize=1)
def _matchers() -> tuple[tuple[str, str, re.Pattern], ...]:
    """(canonical, lower-cased term, pattern) triples for the fallback matcher."""
    out = []

    def add(name: str, term: str, flags: int = 0) -> None:
        out.append((name, term.lower(), _pattern(term, flags)))

    for e in load_taxonomy():
        name, exact = e["name"], e.get("exact", [])
        ignored = {_key(t) for t in [*exact, *e.get("skip", [])]}
        for term in exact:
            add(name, term)
        for term in [name, *e["aliases"]]:
            if _key(term) in ignored:
                continue
            if len(term) <= 2:  # "js", "ml": only match the upper-case form
                add(name, term.upper())
            else:
                add(name, term, re.IGNORECASE)
    return tuple(out)


def match_skills(text: str) -> list[str]:
    """Keyword fallback: canonical taxonomy skills mentioned in `text`, in order of first mention."""
    lowered = text.lower()
    found: dict[str, int] = {}
    for name, term, pat in _matchers():
        if term not in lowered:  # cheap pre-check; running every regex is very slow on large files
            continue
        m = pat.search(text)
        if m and (name not in found or m.start() < found[name]):
            found[name] = m.start()
    return sorted(found, key=found.get)


@lru_cache(maxsize=2048)
def _mention_patterns(skill: str) -> tuple[re.Pattern, ...]:
    """Ways `skill` may be written, case-exact patterns first."""
    entry = _entries().get(_key(normalize_skill(skill)))
    if entry:
        skip = {_key(t) for t in entry.get("skip", [])}
        terms = [t for t in [entry["name"], *entry["aliases"]] if _key(t) not in skip]
    else:
        terms = [skill.strip()]
    terms = sorted((t for t in terms if t), key=len, reverse=True)
    as_written = set(entry.get("exact", [])) if entry else set(terms)
    # Other short forms ("js", "ml") only count in upper case.
    exact = [_pattern(t if len(t) > 2 or t in as_written else t.upper()) for t in terms]
    return tuple(exact + [_pattern(t, re.IGNORECASE) for t in terms if len(t) > 2])


def mention_spans(text: str, skill: str) -> list[tuple[int, int]]:
    """Every place `text` names `skill`: as strictly as match_skills, or loosely if that finds nothing."""
    name, lowered = normalize_skill(skill), text.lower()
    spans = {m.span() for n, term, pattern in _matchers() if n == name and term in lowered
             for m in pattern.finditer(text)}
    if not spans:
        spans = {m.span() for pattern in _mention_patterns(skill) for m in pattern.finditer(text)}
    return sorted(spans)


def find_mention(text: str, skill: str) -> str | None:
    """The words in `text` that name `skill` (canonical name or alias), or None.

    Looser than match_skills (it ignores the capitalisation of words like "React"),
    so use it only to locate or confirm a skill already identified some other way.
    """
    for pattern in _mention_patterns(skill):
        m = pattern.search(text)
        if m:
            return m.group(0)
    return None
