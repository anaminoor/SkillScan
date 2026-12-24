"""Resume parsing: bytes -> clean text, then text -> skills profile.

Privacy: uploads are handled in memory only. This module never writes a file,
never logs or prints resume text, and ParseError messages never contain any of
it. LLM calls go through backend.llm only.
"""
import io
import logging
import re
import unicodedata

from backend import llm, proficiency, skills
from backend.schemas import ExtractionResult, ResumeProfile

MAX_BYTES = 5 * 1024 * 1024
MAX_PROMPT_CHARS = 30_000
# Under a per-minute token limit (Groq's), the resume must fit in one request twice over, since
# the answer copies its bullets: this share of the limit, less the instructions, halved.
SHARE_OF_LIMIT = 0.75
ALLOWED = {".pdf", ".docx", ".txt"}

# pypdf's warnings can quote bytes from the file, which would put resume text in logs.
logging.getLogger("pypdf").setLevel(logging.CRITICAL + 1)


class ParseError(ValueError):
    """A user-facing problem with an upload. The message is safe to show and log.

    code says which problem it is, for API clients: unsupported_type, too_large, empty,
    password_protected, scanned_pdf, no_text or unreadable.
    """

    def __init__(self, message: str, code: str = "unreadable"):
        super().__init__(message)
        self.code = code


# ---------------------------------------------------------------- text cleaning

_PAGE_LABEL = re.compile(r"^(?:page\s*\d{1,3}(?:\s*(?:of|/)\s*\d{1,3})?|-\s*\d{1,3}\s*-)$", re.I)
_BARE_NUMBER = re.compile(r"^\d{1,3}(?:\s*(?:of|/)\s*\d{1,3})?$", re.I)
_BULLET = re.compile(r"^(?:[-*•▪◦●■–—]|\d+[.)])\s")
_INVISIBLE = re.compile(r"[\x00-\x08\x0e-\x1f\xad\u200b-\u200d\u2060\ufeff]")
# The lookbehind keeps this linear: without it, one very long word takes quadratic time.
_HYPHEN_BREAK = re.compile(r"(?<![A-Za-z])([A-Za-z]+)-[ \t]*\n[ \t]*([a-z]+)")
# A line ending in one of these is unfinished, whatever the next line starts with.
_OPEN_ENDING = re.compile(r"(?:,|&|\b(?:a|an|and|by|for|from|in|of|on|or|the|to|using|with))$")
MIN_WRAPPED_LINE = 25  # shorter lines before a lowercase line are usually headings or names


def _join_hyphen(m: re.Match) -> str:
    left, right = m.group(1), m.group(2)
    joined, compound = left + right, f"{left}-{right}"
    if skills.is_known(joined):  # "Java-script"
        return joined
    # Keep real hyphens ("scikit-learn", "Python-based"); drop line-wrap ones ("exper-ience").
    return compound if skills.is_known(compound) or skills.is_known(left) else joined


def _page_lines(page: str) -> list[str]:
    """Tidy one page's lines and drop its page-number noise."""
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in page.split("\n")]
    lines = [ln for ln in lines if not _PAGE_LABEL.match(ln)]
    filled = [i for i, ln in enumerate(lines) if ln]
    edges = {filled[0], filled[-1]} if filled else set()
    # A bare number is only a page number at the top or bottom of a page.
    return [ln for i, ln in enumerate(lines) if not (i in edges and _BARE_NUMBER.match(ln))]


def _continues(prev: str, line: str) -> bool:
    if not prev or _BULLET.match(line):
        return False
    if _OPEN_ENDING.search(prev):
        return True
    return line[0].islower() and len(prev) >= MIN_WRAPPED_LINE and not prev.endswith((".", ":", ";", "!", "?"))


def clean_text(raw: str) -> str:
    """Collapse whitespace, rejoin broken lines, and drop page-number lines.

    Form feeds in `raw` mark page breaks.
    """
    text = unicodedata.normalize("NFKC", raw)  # PDF ligatures ("ﬂ" -> "fl"), non-breaking spaces
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = _INVISIBLE.sub("", text)
    text = "\x0c".join("\n".join(_page_lines(page)) for page in text.split("\x0c"))
    text = _HYPHEN_BREAK.sub(_join_hyphen, text.replace("\x0c", "\n"))

    out: list[list[str]] = []  # each output line, as the source lines that make it up
    for line in text.split("\n"):
        if line and out and _continues(out[-1][-1], line):
            out[-1].append(line)
        elif line or (out and out[-1] != [""]):  # collapse runs of blank lines
            out.append([line])
    return "\n".join(" ".join(parts) for parts in out).strip()


# ---------------------------------------------------------------- file -> text

def _ext(filename: str) -> str:
    m = re.search(r"\.[A-Za-z0-9]+$", filename or "")
    return m.group(0).lower() if m else ""


# The file readers catch every exception on purpose: corrupt files raise many types
# (zlib, lxml, ...) whose messages can quote file content.

def _pdf_text(data: bytes) -> str:
    """Text of every page, separated by form feeds."""
    from pypdf import PdfReader

    try:
        reader = PdfReader(io.BytesIO(data))
        # Many PDFs are "encrypted" with an empty password (permissions only) and open fine.
        if reader.is_encrypted and not reader.decrypt(""):
            raise ParseError("This PDF is password-protected. Remove the password and upload it again.",
                             "password_protected")
        pages = [page.extract_text() or "" for page in reader.pages]
    except ParseError:
        raise
    except Exception:
        raise ParseError("Could not read this PDF. It may be corrupt; try exporting it again.") from None
    return "\x0c".join(pages)


_MC_FALLBACK = "{http://schemas.openxmlformats.org/markup-compatibility/2006}Fallback"


def _docx_text(data: bytes) -> str:
    """Every body paragraph in document order, including tables, text boxes and content controls.

    Walking the XML visits each paragraph once, so merged table cells are not repeated.
    Page headers and footers are not read.
    """
    from docx import Document
    from docx.oxml.ns import qn

    p_tag, r_tag = qn("w:p"), qn("w:r")
    try:
        body = Document(io.BytesIO(data)).element.body
        parts = []
        for para in body.iter(p_tag):
            # Word stores each text box twice; skip the legacy fallback copy.
            if any(a.tag == _MC_FALLBACK for a in para.iterancestors()):
                continue
            runs = (r for r in para.iter(r_tag) if next(r.iterancestors(p_tag)) == para)
            parts.append("".join(r.text for r in runs))
    except Exception:
        raise ParseError("Could not read this DOCX file. It may be corrupt.") from None
    return "\n".join(parts)


def _plain_text(data: bytes) -> str:
    if b"\x00" in data:
        raise ParseError("This file does not look like plain text. Upload a PDF, DOCX or .txt file.")
    try:
        return data.decode("utf-8-sig")
    except UnicodeDecodeError:
        return data.decode("cp1252", errors="replace")


def extract_text(data: bytes, filename: str) -> str:
    """Return clean text from an uploaded PDF, DOCX or plain-text resume (all in memory)."""
    ext = _ext(filename)
    if ext not in ALLOWED:
        raise ParseError("Unsupported file type. Upload a PDF, DOCX or .txt file.", "unsupported_type")
    if len(data) > MAX_BYTES:
        raise ParseError(f"File is too large (limit {MAX_BYTES // (1024 * 1024)} MB).", "too_large")
    if not data:
        raise ParseError("The file is empty.", "empty")

    if ext == ".pdf":
        if not data.lstrip().startswith(b"%PDF"):
            raise ParseError("This file is not a valid PDF.")
        text = clean_text(_pdf_text(data))
        if not text:
            raise ParseError(
                "No text could be extracted from this PDF. It may be a scanned image; "
                "OCR is not supported yet. Upload a text-based PDF, DOCX or .txt file.",
                "scanned_pdf",
            )
        return text
    if ext == ".docx":
        if not data.startswith(b"PK"):
            raise ParseError("This file is not a valid DOCX.")
        text = clean_text(_docx_text(data))
    else:
        text = clean_text(_plain_text(data))
    if not text:
        raise ParseError("No text was found in this file.", "no_text")
    return text


# ---------------------------------------------------------------- text -> skills

_PROMPT = (
    "Extract structured data from the resume below. Only include what the resume "
    "explicitly states; do not infer or add skills, projects or jobs. 'skills' lists "
    "technical skills and tools. Each project/experience entry keeps its bullet points "
    "verbatim in 'bullets'.\n\nRESUME:\n"
)


def _normalized(profile: ResumeProfile, text: str) -> ResumeProfile:
    """Canonical skill names, without any the resume only names to say its owner lacks them."""
    items = [*profile.projects, *profile.experience]
    named = skills.normalize_skills([*profile.skills, *(s for item in items for s in item.skills)])
    lacking = {s.casefold() for s in proficiency.negated_skills(text, named)}

    def kept(names: list[str]) -> list[str]:
        return [s for s in skills.normalize_skills(names) if s.casefold() not in lacking]

    profile.skills = kept(profile.skills)
    for item in items:
        item.skills = kept(item.skills)
    return profile


def prompt_chars() -> int:
    """How much of a resume goes to the LLM: MAX_PROMPT_CHARS, or less under a per-minute token
    limit. Skills past the cut are still found by keyword matching over the whole text."""
    limit = llm.token_limit()
    if limit is None:
        return MAX_PROMPT_CHARS
    room = (limit * SHARE_OF_LIMIT - llm.prompt_tokens(_PROMPT, ResumeProfile)) / 2
    return max(0, min(MAX_PROMPT_CHARS, int(room * llm.CHARS_PER_TOKEN)))


def extract_profile(text: str) -> ExtractionResult:
    """Skills/projects/experience via the fast LLM; keyword fallback if the LLM is unusable.

    Invalid model output is retried once. Any other LLM failure (no key, request
    error, unknown provider) goes straight to the fallback.
    """
    prompt = _PROMPT + text[:prompt_chars()]
    reason, rate_limited = "", False
    for _attempt in range(2):
        try:
            profile = _normalized(llm.generate_json(prompt, ResumeProfile, fast=True), text)
            return ExtractionResult(
                profile=profile, method="llm",
                learning=proficiency.learning_skills(proficiency.without_negated(text), profile.skills),
            )
        except llm.LLMOutputError as e:
            reason = str(e)
        except llm.LLMError as e:
            reason, rate_limited = str(e), e.rate_limited
            break
    return keyword_profile(text, reason, rate_limited)


def keyword_profile(text: str, reason: str | None = None, rate_limited: bool = False) -> ExtractionResult:
    """Skills by the taxonomy alone, with no LLM: what a scan uses. Projects and jobs are left
    empty; the resume's bullets are found by their markers (rewriter.bullet_headings)."""
    stated = proficiency.without_negated(text)  # "no experience with React" claims nothing
    found = skills.match_skills(stated)
    return ExtractionResult(
        profile=ResumeProfile(skills=found),
        learning=proficiency.learning_skills(stated, found),
        method="taxonomy",
        fallback_reason=reason,
        rate_limited=rate_limited,
    )
