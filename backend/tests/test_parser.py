"""Parser, schema and skills tests. Mock LLM provider only: no SDK, no network, no key."""
import io
import json
import logging

import pytest
from docx import Document
from pypdf import PdfWriter

from backend import config, llm, parser, skills
from backend.schemas import AnalysisResult, ExtractionResult, ResumeProfile

SECRET = "ZEBRA-PRIVATE-9137"


# ---------------------------------------------------------------- helpers

def make_pdf(lines: list[str]) -> bytes:
    """A minimal one-page text PDF, built in memory."""
    esc = lambda s: s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = "BT /F1 12 Tf 72 720 Td 14 TL " + " ".join(f"({esc(ln)}) Tj T*" for ln in lines) + " ET"
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] /Contents 4 0 R "
        "/Resources << /Font << /F1 5 0 R >> >> >>",
        f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for i, body in enumerate(objs, 1):
        offsets.append(len(out))
        out += f"{i} 0 obj\n{body}\nendobj\n".encode("latin-1")
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode()
    out += b"".join(f"{o:010d} 00000 n \n".encode() for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    return out


def blank_pdf() -> bytes:
    w = PdfWriter()
    w.add_blank_page(width=612, height=792)
    buf = io.BytesIO()
    w.write(buf)
    return buf.getvalue()


def make_docx(paragraphs: list[str], table_cells: list[str] | None = None) -> bytes:
    doc = Document()
    for p in paragraphs:
        doc.add_paragraph(p)
    if table_cells:
        t = doc.add_table(rows=1, cols=len(table_cells))
        for cell, text in zip(t.rows[0].cells, table_cells):
            cell.text = text
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


@pytest.fixture(autouse=True)
def mock_llm(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "mock")
    llm.clear_mock_responses()
    yield
    llm.clear_mock_responses()


VALID = {
    "skills": ["Pytorch", "python", "PyTorch", "pytorch", "SQL"],
    "projects": [{"name": "Classifier", "bullets": ["Built an image classifier using PyTorch"], "skills": ["pytorch"]}],
    "experience": [],
}


# ---------------------------------------------------------------- text cleaning

def test_clean_text_collapses_whitespace_and_blank_lines():
    out = parser.clean_text("Jane   Doe\t\n\n\n\n  Skills   Python\n")
    assert out == "Jane Doe\n\nSkills Python"


def test_clean_text_rejoins_wrapped_lines_and_hyphenation():
    raw = "Built a pipeline that processes\nlarge datasets and improved exper-\nience for users.\n- Next bullet\n- Another"
    out = parser.clean_text(raw)
    assert out.splitlines()[0] == "Built a pipeline that processes large datasets and improved experience for users."
    assert out.splitlines()[1:] == ["- Next bullet", "- Another"]


def test_clean_text_drops_page_numbers_but_keeps_content():
    out = parser.clean_text("Education\nBSc Computer Science\n2\nPage 3 of 4\n- 5 -\nSkills\nPython")
    assert out.splitlines() == ["Education", "BSc Computer Science", "Skills", "Python"]


# ---------------------------------------------------------------- file parsing

def test_parse_plain_text():
    assert parser.extract_text(b"Skills\nPython, SQL\n", "resume.txt") == "Skills\nPython, SQL"


def test_parse_plain_text_cp1252_fallback():
    assert "café" in parser.extract_text("Skills: café".encode("cp1252"), "r.txt")


def test_parse_pdf():
    text = parser.extract_text(make_pdf(["Jane Doe", "Skills: Python, SQL"]), "resume.pdf")
    assert "Jane Doe" in text and "Python, SQL" in text


def test_parse_docx_paragraphs_and_tables():
    text = parser.extract_text(make_docx(["Jane Doe", "Built things with PyTorch"], ["Python", "Git"]), "Resume.DOCX")
    assert "Jane Doe" in text and "PyTorch" in text and "Python" in text and "Git" in text


@pytest.mark.parametrize("name", ["resume.exe", "resume.doc", "resume.png", "resume", ""])
def test_rejects_wrong_file_type(name):
    with pytest.raises(parser.ParseError, match="Unsupported file type"):
        parser.extract_text(b"whatever", name)


def test_rejects_content_not_matching_extension():
    with pytest.raises(parser.ParseError, match="not a valid PDF"):
        parser.extract_text(b"just text", "resume.pdf")
    with pytest.raises(parser.ParseError, match="not a valid DOCX"):
        parser.extract_text(b"just text", "resume.docx")
    with pytest.raises(parser.ParseError, match="plain text"):
        parser.extract_text(b"abc\x00\x01\x02", "resume.txt")


def test_rejects_oversized_file_before_parsing():
    big = b"a" * (parser.MAX_BYTES + 1)
    with pytest.raises(parser.ParseError, match="too large"):
        parser.extract_text(big, "resume.txt")
    # exactly at the limit is accepted
    assert parser.extract_text(b"a" * parser.MAX_BYTES, "resume.txt")


def test_empty_file_and_empty_text_rejected():
    with pytest.raises(parser.ParseError, match="empty"):
        parser.extract_text(b"", "resume.txt")
    with pytest.raises(parser.ParseError, match="No text"):
        parser.extract_text(b"  \n\n 3 \n", "resume.txt")


def test_pdf_without_text_gives_friendly_ocr_error():
    with pytest.raises(parser.ParseError) as exc:
        parser.extract_text(blank_pdf(), "scan.pdf")
    assert "OCR is not supported yet" in str(exc.value)


def test_corrupt_pdf_and_docx_errors_do_not_leak_content():
    with pytest.raises(parser.ParseError) as exc:
        parser.extract_text(b"%PDF-1.4\n" + SECRET.encode() + b"\n garbage", "resume.pdf")
    assert SECRET not in str(exc.value) and exc.value.__cause__ is None
    with pytest.raises(parser.ParseError) as exc:
        parser.extract_text(b"PK\x03\x04" + SECRET.encode(), "resume.docx")
    assert SECRET not in str(exc.value) and exc.value.__cause__ is None


def test_password_protected_pdf_rejected():
    w = PdfWriter()
    w.add_blank_page(width=100, height=100)
    w.encrypt("pw")
    buf = io.BytesIO()
    w.write(buf)
    with pytest.raises(parser.ParseError, match="password"):
        parser.extract_text(buf.getvalue(), "locked.pdf")


# ---------------------------------------------------------------- privacy

def test_no_logging_printing_or_disk_writes(tmp_path, monkeypatch, capsys, caplog):
    monkeypatch.chdir(tmp_path)
    caplog.set_level(logging.DEBUG)
    llm.set_mock_response(ResumeProfile, VALID)
    text = parser.extract_text(make_pdf([f"Name {SECRET}", "Python"]), "r.pdf")
    parser.extract_profile(text)
    llm.set_mock_response(ResumeProfile, ["not json", "still not json"])
    parser.extract_profile(text)  # retry + fallback path
    out = capsys.readouterr()
    assert SECRET not in out.out + out.err + caplog.text
    assert list(tmp_path.iterdir()) == []


# ---------------------------------------------------------------- skill extraction

def test_extract_profile_with_llm_normalizes_and_dedupes():
    llm.set_mock_response(ResumeProfile, VALID)
    result = parser.extract_profile("irrelevant resume text")
    assert isinstance(result, ExtractionResult) and result.method == "llm"
    assert result.profile.skills == ["PyTorch", "Python", "SQL"]
    assert result.profile.projects[0].skills == ["PyTorch"]
    assert llm.mock_call_count(ResumeProfile) == 1


def test_invalid_llm_json_is_retried_once_then_succeeds():
    llm.set_mock_response(ResumeProfile, ["this is not json", {"skills": ["Git"]}])
    result = parser.extract_profile("resume")
    assert result.method == "llm" and result.profile.skills == ["Git"]
    assert llm.mock_call_count(ResumeProfile) == 2


def test_schema_invalid_llm_json_is_retried():
    llm.set_mock_response(ResumeProfile, [{"skills": "Python"}, {"skills": ["Python"]}])
    assert parser.extract_profile("resume").profile.skills == ["Python"]
    assert llm.mock_call_count(ResumeProfile) == 2


def test_two_invalid_outputs_fall_back_to_taxonomy():
    llm.set_mock_response(ResumeProfile, ["nope", "still nope"])
    result = parser.extract_profile("I use pytorch and Docker with k8s daily")
    assert llm.mock_call_count(ResumeProfile) == 2  # exactly one retry
    assert result.method == "taxonomy"
    assert result.profile.skills == ["PyTorch", "Docker", "Kubernetes"]


def test_llm_failure_falls_back_without_retry():
    # nothing registered -> a plain LLMError (like a missing key or request failure)
    result = parser.extract_profile("Skills: Python, SQL")
    assert result.method == "taxonomy" and result.profile.skills == ["Python", "SQL"]
    assert llm.mock_call_count(ResumeProfile) == 0


def test_fallback_not_used_when_llm_succeeds():
    llm.set_mock_response(ResumeProfile, {"skills": ["Git"]})
    assert parser.extract_profile("Python SQL Docker").profile.skills == ["Git"]


# ---------------------------------------------------------------- taxonomy

def test_taxonomy_size_and_integrity():
    tax = skills.load_taxonomy()
    assert len(tax) >= 150
    seen: dict[str, str] = {}
    for e in tax:
        for term in [e["name"], *e["aliases"]]:
            k = term.casefold()
            assert seen.setdefault(k, e["name"]) == e["name"], f"{term!r} maps to two skills"


@pytest.mark.parametrize("raw,want", [
    ("Pytorch", "PyTorch"), ("pytorch", "PyTorch"), ("PYTORCH", "PyTorch"),
    ("js", "JavaScript"), ("javascript", "JavaScript"), ("ml", "Machine Learning"),
    ("machine  learning", "Machine Learning"), ("k8s", "Kubernetes"), ("Postgres", "PostgreSQL"),
    ("  Rust ", "Rust"), ("SomeNewTool", "SomeNewTool"),
])
def test_normalize_skill(raw, want):
    assert skills.normalize_skill(raw) == want


def test_normalize_skills_dedupes_unknown_names_case_insensitively():
    assert skills.normalize_skills(["FooBar", "foobar", "", "Js", "JavaScript"]) == ["FooBar", "JavaScript"]


def test_match_skills_boundaries_and_case():
    assert skills.match_skills("Wrote C++ and Java services") == ["C++", "Java"]
    assert skills.match_skills("I know C, R and Go") == ["C", "R", "Go"]
    assert skills.match_skills("We go to the rest of the team to express interest") == []
    assert skills.match_skills("PostgreSQL and SQL") == ["PostgreSQL", "SQL"]
    assert skills.match_skills("Built with JS and ML") == ["JavaScript", "Machine Learning"]
    assert skills.match_skills("Node.js, .NET and ASP.NET") == ["Node.js", ".NET", "ASP.NET"]


# ---------------------------------------------------------------- schemas

def test_mock_data_validates_against_schemas():
    path = config.ROOT / "mock_data.json"
    result = AnalysisResult.model_validate_json(path.read_text(encoding="utf-8"))
    assert result.matches and result.resume_skills
    first = result.matches[0]
    assert first.missing_skills[0].importance in {"high", "medium", "low"}
    assert first.bullets[0].original and first.diff.matched


def test_schemas_reject_bad_values():
    from pydantic import ValidationError

    from backend.schemas import JobMatch, MissingSkill

    with pytest.raises(ValidationError):
        MissingSkill(skill="Docker", importance="urgent", suggestion="x")
    with pytest.raises(ValidationError):
        JobMatch(job_id="j", title="t", company="c", score=101)
