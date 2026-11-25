"""Every test runs on the mock LLM provider, whatever .env says: no API key, no network."""
import pytest

from backend import config, llm


@pytest.fixture(autouse=True)
def mock_llm(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "mock")
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    llm.clear_mock_responses()
    yield
    llm.clear_mock_responses()
