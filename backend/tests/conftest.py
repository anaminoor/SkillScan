"""Every test runs on the mock LLM provider and a fake embedder, whatever .env says:
no API key, no network, no model download, and never the real job index."""
import pytest

from backend import config, llm, retriever
from backend.tests.fakes import fake_embed


@pytest.fixture(autouse=True)
def mock_llm(monkeypatch):
    monkeypatch.setattr(config, "LLM_PROVIDER", "mock")
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    llm.clear_mock_responses()
    yield
    llm.clear_mock_responses()


@pytest.fixture(autouse=True)
def no_real_model(monkeypatch, tmp_path):
    def refuse(name):
        raise AssertionError("tests must not load the embedding model")

    monkeypatch.setattr(retriever, "_load_model", refuse)
    monkeypatch.setattr(retriever, "embed_texts", fake_embed)
    monkeypatch.setattr(config, "CHROMA_PATH", str(tmp_path / "chroma"))
    monkeypatch.setattr(config, "EMBEDDING_MODEL", "fake-model")
