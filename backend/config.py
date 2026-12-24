"""Central configuration, loaded from environment / .env (never hard-coded)."""
import os
from pathlib import Path

from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
# The project's .env beats variables already in the environment, so a stale one (such as an old
# Windows user GEMINI_API_KEY) cannot shadow it. With no .env, as on a host that sets real
# environment variables, those are used unchanged.
load_dotenv(ROOT / ".env", override=True)

# LLM backend: "groq" (the main one), "claude", "gemini", or "mock" (canned JSON, no key needed).
# Only the provider named here is ever called.
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "mock").strip().lower()
GROQ_API_KEY = os.getenv("GROQ_API_KEY", "")
# Groq: one model for skill extraction (reasoning "low") and bullet rewrites (GROQ_REASONING_EFFORT).
GROQ_MODEL = os.getenv("GROQ_MODEL", "").strip() or "openai/gpt-oss-120b"
GROQ_REASONING_EFFORT = os.getenv("GROQ_REASONING_EFFORT", "").strip().lower() or "medium"
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
CLAUDE_MODEL = os.getenv("CLAUDE_MODEL", "claude-sonnet-5-5")
CLAUDE_MODEL_FAST = os.getenv("CLAUDE_MODEL_FAST", "claude-haiku-5-5")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
# Gemini: GEMINI_MODEL rewrites bullets; GEMINI_MODEL_FAST, a Flash-Lite model, extracts skills
# from resumes and job postings, falling back to GEMINI_MODEL if it stays busy.
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.8-flash")
GEMINI_MODEL_FAST = os.getenv("GEMINI_MODEL_FAST", "").strip() or "gemini-3.5-flash-lite"
# How much GEMINI_MODEL_FAST thinks: minimal, low, medium or high, as that model supports
# (gemini-3.8-flash has no "minimal"); empty leaves the model's own default.
GEMINI_THINKING_FAST = os.getenv("GEMINI_THINKING_FAST", "minimal").strip().lower()
# Optional: tried once when GEMINI_MODEL stays overloaded or rate-limited after retries.
GEMINI_MODEL_FALLBACK = os.getenv("GEMINI_MODEL_FALLBACK", "").strip()
# A relative CHROMA_PATH is relative to the project, not to wherever a script is run from.
CHROMA_PATH = str(ROOT / os.getenv("CHROMA_PATH", "chroma_db"))
EMBEDDING_MODEL = os.getenv("EMBEDDING_MODEL", "all-MiniLM-L6-v2")
# The model exported to ONNX (backend/scripts/export_onnx.py); relative paths are from the project.
EMBEDDING_MODEL_DIR = str(ROOT / os.getenv("EMBEDDING_MODEL_DIR", f"models/{EMBEDDING_MODEL}-onnx"))
FRONTEND_DIR = ROOT / "frontend"


def _number(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, "") or default)
    except ValueError:
        return default


# Groq's tokens-per-minute limit for GROQ_MODEL, used until its responses report the real one.
GROQ_TPM = int(_number("GROQ_TPM", 8000))

# API. Origins allowed to call it from a browser, comma-separated (such as https://app.example.com);
# empty allows only pages served by this app itself.
CORS_ORIGINS = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]
# Analyses one client IP may start per minute; 0 turns the limit off.
RATE_LIMIT_PER_MINUTE = int(_number("RATE_LIMIT_PER_MINUTE", 5))
# Threads ONNX Runtime may use to embed; 0 = its default (one per core it sees). Set 1 on hosts
# with a fraction of a CPU: a container sees the host's cores, not its share of them.
EMBEDDING_THREADS = max(0, int(_number("EMBEDDING_THREADS", 0)))
# Seconds one analysis may take (it makes no LLM call) before it gives up with an error.
ANALYZE_DEADLINE_SECONDS = _number("ANALYZE_DEADLINE_SECONDS", 30)
# Bullet rewrites (POST /api/rewrite, one job each) one client IP may ask for per minute; 0 = no limit.
RATE_LIMIT_REWRITES_PER_MINUTE = int(_number("RATE_LIMIT_REWRITES_PER_MINUTE", 10))
# Seconds the LLM gets for one job's rewrite before it answers "busy, try again".
REWRITE_DEADLINE_SECONDS = _number("REWRITE_DEADLINE_SECONDS", 45)
# Rewrites the whole server may make per UTC day, for every client together; 0 = no cap. One
# rewrite is 1-2 LLM requests (rarely 4 with retries), so 40 stays under Groq's 100 a day.
REWRITES_PER_DAY = int(_number("REWRITES_PER_DAY", 40))
# Behind a host's proxy: how many proxies append to X-Forwarded-For in front of the app (0 = none:
# the headers are ignored and the TCP peer is the client). Never more than the host really has,
# or a client could pick its own address.
TRUSTED_PROXY_HOPS = int(_number("TRUSTED_PROXY_HOPS", 0))
# Or a header the host sets itself and overwrites, such as Fly-Client-IP; empty = not used.
CLIENT_IP_HEADER = os.getenv("CLIENT_IP_HEADER", "").strip()
# 1 turns on GET /api/client-ip, which shows a caller how the app sees their own request (the
# address it keys rate limits by, and the proxy headers it came with), to check TRUSTED_PROXY_HOPS
# after deploying. Off by default; turn it off again once checked.
CLIENT_IP_CHECK = os.getenv("CLIENT_IP_CHECK", "").strip() == "1"
