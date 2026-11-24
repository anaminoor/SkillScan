"""Resume parsing: bytes -> clean text, then text -> skills profile.

Privacy: uploads are handled in memory only. This module never writes a file,
never logs or prints resume text, and ParseError messages never contain any of
it. LLM calls go through backend.llm only.
"""
import io
import re
import zipfile

from backend import llm, skills
from backend.schemas import ExtractionResult, ResumeProfile

MAX_BYTES = 5 * 1024 * 1024
MAX_PROMPT_CHARS = 30_000
ALLOWED = {".pdf": "PDF", ".docx": "DOCX", ".txt": "text"}


class ParseError(ValueError):
    """A user-facing problem with an upload. The message is safe to show and log."""


# ---------------------------------------------------------------- text cleaning

_PAGE_NOISE = re.compile(r"^\s*(?:page\s*)?\d{1,3}(?:\s*(?:of|/)\s*\d{1,3})?\s*$|^\s*-\s*\d{1,3}\s*-\s*$", re.I)
_BULLET = re.compile(r"^\s*(?:[-*•▪◦●■–—]|\d+[.)])\s")


def clean_text(raw: str) -> str:
    """Collapse whitespace, rejoin broken lines, and drop page-number lines."""
    text = raw.replace("\r\n", "\n").replace("\r", "\n").replace("\x0c", "\n")
    text = text.replace("\x00", "").replace("\xa0", " ")
    text = re.sub(r"(?<=[a-z])-\n(?=[a-z])", "", text)  # exper-\nience -> experience
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in text.split("\n")]
    lines = [ln for ln in lines if not _PAGE_NOISE.match(ln)]

    out: list[str] = []
    for ln in lines:
        if not ln:
            if out and out[-1] != "":
                out.append("")
            continue
        prev = out[-1] if out else ""
        # A line that starts lowercase and follows an unfinished line is a wrapped continuation.
        if prev and not _BULLET.match(ln) and ln[0].islower() and not prev.endswith((".", ":", ";", "!", "?")):
            out[-1] = f"{prev} {ln}"
        else:
            out.append(ln)
    return "\n".join(out).strip()


# ---------------------------------------------------------------- file -> text

def _ext(filename: str) -> str:
    m = re.search(r"\.[A-Za-z0-9]+$", filename or "")
    return m.group(0).lower() if m else ""


def _pdf_text(data: bytes) -> str:
    from pypdf import PdfReader
    from pypdf.errors import PyPdfError

    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted:
            raise ParseError("This PDF is password-protected. Remove the password and upload it again.")
        pages = [page.extract_text() or "" for page in reader.pages]
    except ParseError:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError, OSError, RecursionError):
        raise ParseError("Could not read this PDF. It may be corrupt; try exporting it again.") from None
    return "\n".join(pages)


def _docx_text(data: bytes) -> str:
    from docx import Document
    from docx.opc.exceptions import PackageNotFoundError

    try:
        doc = Document(io.BytesIO(data))
        parts = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                parts.extend(cell.text for cell in row.cells)
    except (PackageNotFoundError, zipfile.BadZipFile, KeyError, ValueError, OSError):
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
        raise ParseError("Unsupported file type. Upload a PDF, DOCX or .txt file.")
    if len(data) > MAX_BYTES:
        raise ParseError(f"File is too large (limit {MAX_BYTES // (1024 * 1024)} MB).")
    if not data:
        raise ParseError("The file is empty.")

    if ext == ".pdf":
        if not data.lstrip().startswith(b"%PDF"):
            raise ParseError("This file is not a valid PDF.")
        text = clean_text(_pdf_text(data))
        if not text:
            raise ParseError(
                "No text could be extracted from this PDF. It may be a scanned image; "
                "OCR is not supported yet. Upload a text-based PDF, DOCX or .txt file."
            )
        return text
    if ext == ".docx":
        if not data.startswith(b"PK"):
            raise ParseError("This file is not a valid DOCX.")
        text = clean_text(_docx_text(data))
    else:
        text = clean_text(_plain_text(data))
    if not text:
        raise ParseError("No text was found in this file.")
    return text


# ---------------------------------------------------------------- text -> skills

_PROMPT = (
    "Extract structured data from the resume below. Only include what the resume "
    "explicitly states; do not infer or add skills, projects or jobs. 'skills' lists "
    "technical skills and tools. Each project/experience entry keeps its bullet points "
    "verbatim in 'bullets'.\n\nRESUME:\n"
)


def _normalized(profile: ResumeProfile) -> ResumeProfile:
    profile.skills = skills.normalize_skills(profile.skills)
    for item in [*profile.projects, *profile.experience]:
        item.skills = skills.normalize_skills(item.skills)
    return profile


def extract_profile(text: str) -> ExtractionResult:
    """Skills/projects/experience via the fast LLM; keyword fallback if the LLM is unusable.

    Invalid model output is retried once. Any other LLM failure (no key, request
    error, unknown provider) goes straight to the fallback.
    """
    prompt = _PROMPT + text[:MAX_PROMPT_CHARS]
    for _attempt in range(2):
        try:
            profile = llm.generate_json(prompt, ResumeProfile, fast=True)
            return ExtractionResult(profile=_normalized(profile), method="llm")
        except llm.LLMOutputError:
            continue
        except llm.LLMError:
            break
    return ExtractionResult(profile=ResumeProfile(skills=skills.match_skills(text)), method="taxonomy")
