"""Parser, schema and skills tests. Mock LLM provider only: no SDK, no network, no key."""
import io
import logging
import random
import zipfile

import pytest
from docx import Document
from docx.oxml import parse_xml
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
    # form feeds are page breaks; bare numbers count only at the top or bottom of a page
    raw = "Education\nBSc Computer Science\n1\n\fPage 2 of 4\nSkills\n- 5 -\nPython\n3 / 4\f4\nAwards"
    lines = [ln for ln in parser.clean_text(raw).splitlines() if ln]
    assert lines == ["Education", "BSc Computer Science", "Skills", "Python", "Awards"]


def test_clean_text_keeps_numbers_in_the_middle_of_a_page():
    raw = "CGPA\n9/10\nTeam size\n12\nEnd"
    assert parser.clean_text(raw) == raw


@pytest.mark.parametrize("raw,want", [
    ("Used scikit-\nlearn daily", "Used scikit-learn daily"),
    ("A Python-\nbased tool", "A Python-based tool"),
    ("Wrote Java-\nscript apps", "Wrote Javascript apps"),
    ("Built Tensor-\nflow models", "Built Tensorflow models"),
    ("Gained exper-\nience", "Gained experience"),
])
def test_clean_text_hyphenated_line_breaks(raw, want):
    assert parser.clean_text(raw) == want


def test_clean_text_fixes_pdf_ligatures_and_invisible_characters():
    raw = "Tensor\ufb02ow \ufb01ne-tuning Py\u200bthon So\u00adftware"
    assert parser.clean_text(raw) == "Tensorflow fine-tuning Python Software"


@pytest.mark.parametrize("raw", [
    "Built REST APIs with\nFastAPI", "Trained models in\nPyTorch", "Skills: Python, SQL,\nDocker",
])
def test_clean_text_joins_unfinished_lines_before_capitals(raw):
    assert parser.clean_text(raw) == raw.replace("\n", " ")


@pytest.mark.parametrize("raw", [
    "Skills\niOS, Swift", "Jane Doe\njane@example.com",
    "Led the migration of our data platform.\nMentored two interns",
])
def test_clean_text_keeps_separate_lines_separate(raw):
    assert parser.clean_text(raw) == raw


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


def test_multi_page_pdf_drops_page_numbers():
    w = PdfWriter()
    for lines in (["Jane Doe", "Skills: Python", "1"], ["Projects", "Built a scraper", "2"]):
        w.append(io.BytesIO(make_pdf(lines)))
    buf = io.BytesIO()
    w.write(buf)
    out = parser.extract_text(buf.getvalue(), "two.pdf")
    assert "Skills: Python" in out and "Built a scraper" in out
    assert not {"1", "2"} & set(out.splitlines())


def test_pdf_with_empty_password_is_readable():
    w = PdfWriter()
    w.append(io.BytesIO(make_pdf(["Skills: Python"])))
    w.encrypt(user_password="", owner_password="owner-only", algorithm="AES-256")
    buf = io.BytesIO()
    w.write(buf)
    assert "Python" in parser.extract_text(buf.getvalue(), "perm.pdf")


def test_docx_merged_and_nested_cells_appear_once_in_document_order():
    doc = Document()
    doc.add_paragraph("FIRST")
    table = doc.add_table(rows=2, cols=3)
    table.cell(0, 0).merge(table.cell(0, 2)).text = "MERGED"
    table.cell(1, 0).add_table(rows=1, cols=1).cell(0, 0).text = "NESTED"
    doc.add_paragraph("LAST")
    buf = io.BytesIO()
    doc.save(buf)
    lines = [ln for ln in parser.extract_text(buf.getvalue(), "t.docx").splitlines() if ln]
    assert lines == ["FIRST", "MERGED", "NESTED", "LAST"]


def test_docx_reads_text_boxes_once_and_content_controls():
    w = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
    mc = "http://schemas.openxmlformats.org/markup-compatibility/2006"
    box = "<w:txbxContent><w:p><w:r><w:t>SIDEBAR-SKILLS</w:t></w:r></w:p></w:txbxContent>"
    textbox = parse_xml(
        f'<w:p xmlns:w="{w}" xmlns:mc="{mc}"><w:r><mc:AlternateContent>'
        f'<mc:Choice Requires="wps"><w:drawing>{box}</w:drawing></mc:Choice>'
        f"<mc:Fallback><w:pict>{box}</w:pict></mc:Fallback></mc:AlternateContent></w:r></w:p>")
    control = parse_xml(
        f'<w:p xmlns:w="{w}"><w:r><w:t xml:space="preserve">Name: </w:t></w:r>'
        "<w:sdt><w:sdtContent><w:r><w:t>IN-CONTROL</w:t></w:r></w:sdtContent></w:sdt></w:p>")
    doc = Document()
    doc.element.body.insert(0, textbox)
    doc.element.body.insert(1, control)
    buf = io.BytesIO()
    doc.save(buf)
    out = parser.extract_text(buf.getvalue(), "t.docx")
    assert out.count("SIDEBAR-SKILLS") == 1
    assert "Name: IN-CONTROL" in out


def test_docx_with_broken_inner_xml_is_a_parse_error():
    good = make_docx([f"{SECRET} Python"])
    out = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(good)) as src, zipfile.ZipFile(out, "w") as dst:
        for item in src.infolist():
            data = src.read(item)
            if item.filename == "word/document.xml":
                data = data[: len(data) // 2]
            dst.writestr(item, data)
    with pytest.raises(parser.ParseError) as exc:
        parser.extract_text(out.getvalue(), "r.docx")
    assert SECRET not in str(exc.value)


@pytest.mark.parametrize("name", ["r.pdf", "r.docx"])
def test_corrupted_files_only_raise_parse_errors_and_log_nothing_private(name, capfd, caplog):
    """Seeded fuzz: random damage must never escape as another exception or reach the logs."""
    caplog.set_level(logging.DEBUG)
    lines = [f"{SECRET} Python"] * 3
    good = make_pdf(lines) if name.endswith("pdf") else make_docx(lines)
    rng = random.Random(1)
    for _ in range(400):
        data = bytearray(good)
        for _ in range(rng.randint(1, 8)):
            i = rng.randrange(8, len(data))
            op = rng.random()
            if op < 0.5:
                data[i] = rng.randrange(256)
            elif op < 0.75:
                del data[i:i + rng.randint(1, 20)]
            else:
                data[i:i] = bytes(rng.randrange(32, 127) for _ in range(rng.randint(1, 10)))
        try:
            parser.extract_text(bytes(data), name)
        except parser.ParseError as e:
            assert SECRET not in str(e)
    out = capfd.readouterr()
    assert SECRET not in out.out + out.err + caplog.text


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


@pytest.mark.parametrize("bad", [{}, {"error": "cannot help"}, {"resume": {"skills": ["Git"]}}])
def test_wrong_shaped_json_is_invalid_not_an_empty_profile(bad):
    llm.set_mock_response(ResumeProfile, bad)
    result = parser.extract_profile("Skills: Python")
    assert llm.mock_call_count(ResumeProfile) == 2
    assert result.method == "taxonomy" and result.profile.skills == ["Python"]


def test_fallback_reason_is_reported_without_resume_text():
    llm.set_mock_response(ResumeProfile, {"skills": SECRET})
    result = parser.extract_profile(f"{SECRET} Python")
    assert "did not match ResumeProfile" in result.fallback_reason
    assert SECRET not in result.fallback_reason
    llm.set_mock_response(ResumeProfile, {"skills": []})
    assert parser.extract_profile("x").fallback_reason is None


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


@pytest.mark.parametrize("text", [
    "Worked in R&D", "Joined the R & D team", "Mentor: R. Kumar", "K. R. Sharma", "Presented to C-level staff",
    "I excel at teamwork", "I react quickly to incidents", "Download my CV", "TS EAMCET rank", "DL No 12345",
    "Helped spark new ideas", "Organised networking events",
])
def test_match_skills_ignores_ordinary_words(text):
    assert skills.match_skills(text) == []


@pytest.mark.parametrize("text,want", [
    ("Wrote Golang services", ["Go"]),
    ("Skills: C, R.", ["C", "R"]),
    ("C/C++", ["C", "C++"]),
    ("Excel, React and Spark", ["Excel", "React", "Apache Spark"]),
    ("Used reactjs with PySpark and MS Excel", ["React", "Apache Spark", "Excel"]),
    ("Computer networking basics", ["Networking"]),
])
def test_match_skills_still_finds_real_mentions(text, want):
    assert skills.match_skills(text) == want


def test_try_parser_script_prints_skills_but_not_resume_text(tmp_path, capsys):
    from backend.scripts import try_parser

    resume = tmp_path / "resume.txt"
    resume.write_text(f"{SECRET}\nSkills: Python, Docker\n", encoding="utf-8")
    assert try_parser.main(["try_parser", str(resume)]) == 0
    out = capsys.readouterr().out
    assert "Python" in out and "Docker" in out and "LLM not used because" in out
    assert SECRET not in out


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
