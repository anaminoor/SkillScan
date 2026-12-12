"""Read an analysis request's form in memory: never a byte of an upload on disk.

Starlette spools an uploaded file to a temporary file once it passes 1 MB. Here the
body is read with a size cap first, then parsed with a spool larger than that cap, so
every upload stays in memory.
"""
from dataclasses import dataclass

from starlette.formparsers import MultiPartException, MultiPartParser
from starlette.requests import Request

from backend import parser

MAX_JD_CHARS = 50_000
# The file, a pasted job description and the multipart framing around them.
MAX_BODY_BYTES = parser.MAX_BYTES + 4 * MAX_JD_CHARS + 64 * 1024


class UploadError(ValueError):
    """A problem with the request itself. The message is safe to show and log."""

    def __init__(self, message: str, code: str, status: int):
        super().__init__(message)
        self.code, self.status = code, status


class _InMemoryParser(MultiPartParser):
    spool_max_size = MAX_BODY_BYTES + 1  # larger than any body read here: an upload never rolls over to disk


@dataclass
class AnalyzeForm:
    data: bytes | None  # the resume file, if one was sent
    filename: str
    jd_text: str


TOO_LARGE = f"The upload is too large (limit {parser.MAX_BYTES // (1024 * 1024)} MB)."


async def _body(request: Request) -> bytes:
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > MAX_BODY_BYTES:
        raise UploadError(TOO_LARGE, "too_large", 413)
    chunks, size = [], 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > MAX_BODY_BYTES:
            raise UploadError(TOO_LARGE, "too_large", 413)
        chunks.append(chunk)
    return b"".join(chunks)


async def read_form(request: Request) -> AnalyzeForm:
    """The `resume` file and `jd_text` field of a multipart/form-data request."""
    if not request.headers.get("content-type", "").lower().startswith("multipart/form-data"):
        raise UploadError("Send the resume as a multipart/form-data upload, in a field named \"resume\".",
                          "bad_request", 415)
    body = await _body(request)

    async def stream():
        yield body
        yield b""

    try:
        form = await _InMemoryParser(request.headers, stream(), max_files=1, max_fields=5,
                                     max_part_size=MAX_BODY_BYTES).parse()
    except (MultiPartException, KeyError, ValueError):  # KeyError: no boundary in the Content-Type
        raise UploadError("The upload could not be read. Try again.", "bad_request", 400) from None
    try:
        resume, jd = form.get("resume"), form.get("jd_text")
        data, filename = None, ""
        if resume is not None and not isinstance(resume, str):
            data, filename = await resume.read(), resume.filename or ""
        jd_text = jd.strip() if isinstance(jd, str) else ""
    finally:
        await form.close()
    if len(jd_text) > MAX_JD_CHARS:
        raise UploadError(f"The job description is too long (limit {MAX_JD_CHARS:,} characters).", "too_large", 413)
    return AnalyzeForm(data, filename, jd_text)
