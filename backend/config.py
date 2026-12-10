"""Central configuration, loaded from environment / .env (never hard-coded)."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
# The project's .env beats variables already in the environment, so a stale one (such as an old
# Windows user GEMINI_API_KEY) cannot shadow it. With no .env, as on a host that sets real
# environment variables, those are used unchanged.
load_dotenv(ROOT / ".env", override=True)

# LLM backend: "claude", "gemini", or "mock" (canned JSON, no key needed).
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "mock").strip().lower()
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")
CLAUDE_MODEL_FAST = os.getenv("CLAUDE_MODEL_FAST", "claude-haiku-5-5")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
# Optional: tried once when GEMINI_MODEL stays overloaded or rate-limited after retries.
GEMINI_MODEL_FALLBACK = os.getenv("GEMINI_MODEL_FALLBACK", "").strip()
# A relative CHROMA_PATH is relative to the project, not to wherever a script is run from.
CHROMA_PATH = str(ROOT / os.getenv("CHROMA_PATH", "chroma_db"))
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")
FRONTEND_DIR = ROOT / "frontend"
