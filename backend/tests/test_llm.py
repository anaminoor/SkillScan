"""LLM layer tests. Mock provider only: no SDK is imported and no network is used."""
import re
from pathlib import Path

import pytest
from pydantic import BaseModel

from backend import config, llm


class Skills(BaseModel):
    skills: list[str]
    count: int


@pytest.fixture(autouse=True)
def mock_provider(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "mock")
    llm.clear_mock_responses()
    yield
    llm.clear_mock_responses()


def test_mock_returns_validated_model():
    llm.set_mock_response(Skills, {"skills": ["Python", "SQL"], "count": 2})
    out = llm.generate_json("any prompt", Skills, fast=True)
    assert isinstance(out, Skills)
    assert out.skills == ["Python", "SQL"] and out.count == 2


def test_fast_flag_accepted_either_way():
    llm.set_mock_response(Skills, {"skills": [], "count": 0})
    assert llm.generate_json("p", Skills, fast=False) == llm.generate_json("p", Skills, fast=True)


def test_invalid_output_raises_without_leaking_values():
    secret = "SECRET-RESUME-TEXT"
    llm.set_mock_response(Skills, {"skills": secret, "count": secret})
    with pytest.raises(llm.LLMError) as exc:
        llm.generate_json("p", Skills)
    assert secret not in str(exc.value)
    assert "skills" in str(exc.value)


def test_prompt_text_never_appears_in_errors():
    prompt = "RESUME: Jane Doe, 12 Privet Drive"
    with pytest.raises(llm.LLMError) as exc:  # nothing registered for Skills
        llm.generate_json(prompt, Skills)
    assert "Jane" not in str(exc.value) and "Privet" not in str(exc.value)


def test_fenced_json_is_accepted():
    parsed = llm._parse('```json\n{"skills": ["Git"], "count": 1}\n```', Skills)
    assert parsed.skills == ["Git"]


def test_non_json_output_is_an_llm_error():
    with pytest.raises(llm.LLMError):
        llm._parse("not json at all", Skills)


def test_unknown_provider_is_an_error(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "nope")
    with pytest.raises(llm.LLMError, match="Unknown LLM_PROVIDER"):
        llm.generate_json("p", Skills)


def test_provider_names_registered():
    assert set(llm.PROVIDERS) == {"claude", "gemini", "mock"}


def test_only_llm_module_imports_an_sdk():
    backend = Path(__file__).resolve().parent.parent
    sdk = re.compile(r"^\s*(?:import|from)\s+(?:anthropic|google\.genai|google)\b", re.MULTILINE)
    offenders = [
        str(p.relative_to(backend))
        for p in backend.rglob("*.py")
        if p.name != "llm.py" and "tests" not in p.parts and sdk.search(p.read_text(encoding="utf-8"))
    ]
    assert offenders == []
