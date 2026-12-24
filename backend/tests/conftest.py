"""Every test runs on the mock LLM provider and a fake embedder, whatever .env says:
no API key, no network, no model download, no sleeping, and never the real job index."""
import pytest

from backend import config, llm, retriever
from backend.tests.fakes import fake_embed


def no_network(payload, timeout):
    raise AssertionError("tests must not call Groq: use the `groq` fixture in test_groq.py")


@pytest.fixture(autouse=True)
def mock_llm(monkeypatch):
    def refuse(seconds):
        raise AssertionError("tests must not sleep: use the `sleeps` fixture to record waits")

    monkeypatch.setattr(config, "LLM_PROVIDER", "mock")
    monkeypatch.setattr(config, "ANTHROPIC_API_KEY", "")
    monkeypatch.setattr(config, "GEMINI_API_KEY", "")
    monkeypatch.setattr(config, "GEMINI_MODEL", "gemini-main")
    monkeypatch.setattr(config, "GEMINI_MODEL_FAST", "gemini-fast")
    monkeypatch.setattr(config, "GEMINI_THINKING_FAST", "minimal")
    monkeypatch.setattr(config, "GEMINI_MODEL_FALLBACK", "")
    monkeypatch.setattr(config, "GROQ_API_KEY", "")
    monkeypatch.setattr(config, "GROQ_MODEL", "groq-model")
    monkeypatch.setattr(config, "GROQ_REASONING_EFFORT", "medium")
    monkeypatch.setattr(config, "GROQ_TPM", 8000)
    monkeypatch.setattr(llm, "_sleep", refuse)
    monkeypatch.setattr(llm, "_groq_post", no_network)
    llm._groq_window.reset()
    llm.clear_mock_responses()
    yield
    llm.clear_mock_responses()


@pytest.fixture
def sleeps(monkeypatch) -> list[float]:
    """The waits llm.py asks for, recorded instead of slept."""
    waits: list[float] = []
    monkeypatch.setattr(llm, "_sleep", waits.append)
    return waits


@pytest.fixture(autouse=True)
def no_real_model(monkeypatch, tmp_path):
    def refuse(name):
        raise AssertionError("tests must not load the embedding model")

    monkeypatch.setattr(retriever, "_load_model", refuse)
    monkeypatch.setattr(retriever, "embed_texts", fake_embed)
    monkeypatch.setattr(config, "CHROMA_PATH", str(tmp_path / "chroma"))
    monkeypatch.setattr(config, "EMBEDDING_MODEL", "fake-model")
