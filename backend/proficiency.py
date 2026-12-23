"""Which skills a resume only says its owner is learning or knows a little, and which it
says its owner lacks.

"Currently learning Docker", "Familiar with AWS and GCP" or "Rust (basic)" earn
half credit. A skill the resume also states without such wording, for example in
a project bullet, counts in full. These are fixed rules rather than an LLM call,
so the result is repeatable. Resume text is only read here, never kept.

A hedge covers just the skills it introduces or follows: in "a basic REST API
with FastAPI", FastAPI is not hedged.

"No experience with React" or "not familiar with Docker or Kubernetes" says the
opposite of having a skill. without_negated() blanks such phrases, so skill
matching and embedding never read them as a claim. It covers just the skills the
phrase lists: in "no experience with React, but built apps in Vue", Vue stays.
"""
import re

from backend import skills

_CUE = re.compile(
    r"\b(?:learning|familiar(?:ity)?|explor(?:ing|ed)|basics?|beginner|novice|elementary|introductory|"
    r"intro(?:duction)? to|exposure|studying|interested in|to learn)\b", re.I)
# "learning" is a hedge only as something the person is doing, not in "machine learning" or "e-learning".
_BEFORE_LEARNING = re.compile(
    r"(?:^[ \t]*[-*•]?|[.;:,(\[|]|[ \t][-–—]|\b(?:currently|now|also|am|and|started|still|actively|while)|\bself-)"
    r"[ \t]*$", re.I)
_NOT_ABOUT_LEVEL = re.compile(r"\b(?:visual|taught|teaching|tutored|tutoring)[ \t]+$", re.I)  # before "basic"

# Words allowed between a cue and the first skill it introduces.
_LEAD_IN = re.compile(
    r"[ \t]*(?:[:\-–—(\[]|(?:with|of|to|in|on|the|a|an|some|knowledge|understanding|experience|exposure|"
    r"familiarity|level|basics|concepts|working|currently|also|tools|technologies|frameworks|languages|"
    r"platforms|cloud|like|such as|include|includes|including|and|both)\b|e\.g\.)[ \t]*", re.I)
_SEPARATOR = re.compile(r"[ \t]*(?:,\s*(?:(?:and|or)\b)?|/|&|\+|\b(?:and|or)\b)[ \t]*", re.I)
_ASIDE = re.compile(r"[ \t]*\([^()\n]*\)")
# A list entry the taxonomy does not know ("Helm"): one or two words that end the entry.
_OTHER_ENTRY = re.compile(
    r"[A-Za-z][\w+#-]*(?: [A-Za-z][\w+#-]*)?(?=[ \t]*(?:,|/|&|\)|;|\.(?:\s|$)|\band\b|\bor\b|\n|$))")
_STRONG = frozenset("strong proficient expert advanced experienced skilled fluent extensive solid".split())
_ENDS_LIST = _STRONG | frozenset("built developed used using with for while but to in on then also".split())

# "Docker (basic)", "Rust - learning", "SQL basics"
_AFTER = re.compile(
    r"[ \t]*(?:(?:\(|\[|[-–—:][ \t])[ \t]*(?:currently[ \t]+)?(?:basics?|beginner|familiar|exploring|novice|"
    r"elementary|introductory|exposure|familiarity|studying|interested|in progress|learning(?![ \t]+(?:rate|curve|management|platform|system)))|basics)\b",
    re.I)

_HEADING = re.compile(
    r"\W*(?:currently[ \t]+)?(?:learning|familiar(?:[ \t]+with)?|familiarity|exploring|basic(?:[ \t]+knowledge)?|"
    r"exposure(?:[ \t]+to)?|beginner|studying|interested in)(?:[ \t]+(?:skills|technologies|tools))?\W*", re.I)
_SECTION = re.compile(
    r"\W*(?:(?:technical |core )?skills|(?:work )?experience|projects|education|certifications?|summary|"
    r"achievements|awards|interests|publications|activities|internships?|languages|tools)\W*", re.I)


def _cues(text: str):
    for m in _CUE.finditer(text):
        before = text[text.rfind("\n", 0, m.start()) + 1 : m.start()]
        word = m.group(0).casefold()
        if word == "learning" and not _BEFORE_LEARNING.search(before):
            continue
        if word.startswith("basic") and _NOT_ABOUT_LEVEL.search(before):
            continue
        yield m


def cue_words(text: str) -> list[str]:
    """The words in `text` used as hedges."""
    return [m.group(0).split()[-1 if m.group(0).casefold() == "to learn" else 0] for m in _cues(text)]


def _listed_after(text: str, pos: int, found: dict[int, int], unknown_first: bool = False) -> list[tuple[int, int]]:
    """Spans of the skills in the list starting at `pos`; `found` maps a skill's start to its end.

    An entry the taxonomy does not know is taken only after a known one, unless `unknown_first`
    ("no experience with cloud platforms, Docker or Kubernetes").
    """
    while pos not in found:
        lead = _LEAD_IN.match(text, pos) or (unknown_first and _SEPARATOR.match(text, pos))
        if not lead or lead.end() <= pos:
            break
        pos = lead.end()
    while pos < len(text) and text[pos] in " \t":
        pos += 1
    spans: list[tuple[int, int]] = []
    while True:
        if pos in found:
            end = found[pos]
        else:
            other = _OTHER_ENTRY.match(text, pos) if spans or unknown_first else None
            if (not other or other.group(0).split()[0].casefold() in _ENDS_LIST
                    or any(pos <= start < other.end() for start in found)):
                return spans
            end = other.end()
        following = re.compile(r"[ \t]*([A-Za-z]+)").match(text, end)
        if following and following.group(1).casefold() in _STRONG:  # "..., Python expert"
            return spans
        spans.append((pos, end))
        if aside := _ASIDE.match(text, end):
            end = aside.end()
        separator = _SEPARATOR.match(text, end)
        if not separator:
            return spans
        pos = separator.end()


def _under_headings(text: str, found: dict[int, int]) -> list[tuple[int, int]]:
    """Lines listed under a heading such as "Currently learning"."""
    spans, inside, listed, offset = [], False, False, 0
    for line in text.split("\n"):
        end = offset + len(line)
        if _HEADING.fullmatch(line):
            inside, listed = True, False
        elif inside and not line.strip():
            inside = not listed  # a blank line before the list is fine, after it the section is over
        elif inside:
            rest = line
            for start, stop in sorted(found.items(), reverse=True):
                if offset <= start and stop <= end:
                    rest = rest[: start - offset] + " " + rest[stop - offset :]
            others = [w for w in re.findall(r"[A-Za-z]{2,}", _ASIDE.sub(" ", rest)) if w.casefold() not in {"and", "or"}]
            if _SECTION.fullmatch(line) or len(others) > 1:
                inside = False
            else:
                spans.append((offset, end))
                listed = True
        offset = end + 1
    return spans


def _mentions(text: str, names: list[str]) -> tuple[dict[str, list[tuple[int, int]]], dict[int, int]]:
    """Where each skill is named, and every such span as start -> end."""
    where = {n: skills.mention_spans(text, n) for n in dict.fromkeys([*skills.match_skills(text), *names])}
    found: dict[int, int] = {}
    for spans in where.values():
        for start, end in spans:
            found[start] = max(end, found.get(start, 0))
    return where, found


# "no experience with", "no prior professional experience in", "not familiar with", "unfamiliar with",
# "never used", "haven't worked with", "zero exposure to"
_NEGATION = re.compile(
    r"\b(?:(?:no|zero|without)(?:[ \t]+(?:prior|previous|professional|commercial|hands-on|real|practical|"
    r"real-world))*[ \t]+(?:experience|exposure|knowledge|familiarity)"
    r"|not[ \t]+(?:yet[ \t]+)?(?:familiar|experienced|proficient|comfortable|skilled)"
    r"|unfamiliar"
    r"|never[ \t]+(?:used|worked|tried|touched|learned|learnt)"
    r"|(?:have|has|had|did|do|does)[ \t]*(?:n't|[ \t]+not)[ \t]+(?:yet[ \t]+)?(?:used|worked|tried|touched|learned|learnt))\b",
    re.I)


def negated_spans(text: str) -> list[tuple[int, int]]:
    """Each phrase that says the resume's owner lacks skills: from its first word to the last skill it lists."""
    _, found = _mentions(text, [])
    out = []
    for cue in _NEGATION.finditer(text):
        listed = _listed_after(text, cue.end(), found, unknown_first=True)
        if any(start in found for start, _ in listed):  # only phrases that name a known skill
            out.append((cue.start(), listed[-1][1]))
    return out


def negated_skills(text: str, names: list[str]) -> list[str]:
    """Those of `names` that `text` mentions only inside negated phrases."""
    phrases = negated_spans(text)
    where, _ = _mentions(text, names)
    return [n for n in names if where[n] and all(any(a <= s and e <= b for a, b in phrases) for s, e in where[n])]


def without_negated(text: str) -> str:
    """`text` with negated skill phrases blanked out. Same length and line breaks, so offsets still hold."""
    chars = list(text)
    for start, end in negated_spans(text):
        for i in range(start, end):
            if chars[i] != "\n":
                chars[i] = " "
    return "".join(chars)


def learning_skills(text: str, names: list[str]) -> list[str]:
    """Those of `names` that `text` only ever mentions as being learned or known a little."""
    where, found = _mentions(text, names)

    hedged = _under_headings(text, found)
    for cue in _cues(text):
        hedged += _listed_after(text, cue.end(), found)

    def is_hedged(start: int, end: int) -> bool:
        return any(a <= start and end <= b for a, b in hedged) or bool(_AFTER.match(text, end))

    return [n for n in names if where[n] and all(is_hedged(*span) for span in where[n])]
