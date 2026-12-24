# SkillScan

Web app that parses a resume, retrieves relevant job descriptions via
embeddings (ChromaDB), and uses an LLM (Claude or Gemini) for skill-gap analysis
and tailored bullet suggestions.

## Stack
- Backend: Python, FastAPI
- Embeddings: all-MiniLM-L6-v2 on ONNX Runtime (backend/embedder.py; no torch at
  run time, model exported by backend/scripts/export_onnx.py); vector store: ChromaDB
- LLM: Groq (main), Claude API or Gemini API, behind backend/llm.py (LLM_PROVIDER
  in .env; "mock" provider for tests and demo with no key)
- Frontend: custom dark "Terminal Radar" UI (see DESIGN.md)

## Rules
- Never fabricate experience in suggested bullets; only rephrase what the
  resume already says.
- LLM outputs must be structured JSON, validated with pydantic.
- API keys come from .env, never hard-coded or committed.
- Keep modules small: llm.py, parser.py, retriever.py, analyzer.py, main.py
- Write a basic test for each module.
- Read DESIGN.md for all UI work. Build the UI against mock_data.json first.
- Commit after each working phase with a clear message.
- Privacy: never store or log uploaded resume text (no disk writes, no log
  lines, no error messages containing it). Process in memory only.
- A scan (/api/analyze) makes no LLM call; only POST /api/rewrite (one job's 1-3
  bullets, on "Tailor my bullets") and scripts/seed_jobs.py do (a test enforces this).
- All LLM calls go through llm.generate_json(prompt, schema, fast). parser.py,
  analyzer.py and every other module must never import an LLM SDK (anthropic,
  google-genai) or call a provider's API (api.groq.com); only llm.py does (a test
  enforces this).
- Provider and models come from .env: LLM_PROVIDER (groq | claude | gemini | mock).
  Only the selected provider is ever called. Groq: GROQ_MODEL (openai/gpt-oss-120b)
  for both, strict structured output, paced under its per-minute token limit.
  Claude: CLAUDE_MODEL for analysis, CLAUDE_MODEL_FAST (Haiku) for skill
  extraction. Gemini: GEMINI_MODEL (a Flash model) for bullet rewrites,
  GEMINI_MODEL_FAST (a Flash-Lite model, thinking GEMINI_THINKING_FAST) for skill
  extraction.
- Tests use the mock provider only: no API key, no network.
- llm.py must never log prompts or responses, and its errors must not contain
  prompt or response text (prompts hold resume text).

## Data
- Seed ~40 realistic, varied job descriptions in backend/data/jobs.json.
- Keep job ingestion generic (backend/scripts/seed_jobs.py) so a Kaggle
  dataset can be loaded later by mapping its columns.

## Evaluation (Phase 10)
- eval/ holds ~10-15 labeled resume/JD pairs and a script that measures
  ranking agreement between retriever output and the labels.

## Deployment
- Before deploying, measure the memory footprint (about 245 MB peak with ONNX
  Runtime on Windows; torch was 590 MB) and confirm it fits the target host.

## Git
- Never add Co-Authored-By, Claude-Session or "Generated with Claude" lines to
  commit messages or PR descriptions.

## Secrets
- Never write real API keys into any tracked file (code, docs, tests, .env.example,
  mock data, commit messages). Keys go only in .env, which is gitignored.
- Before every push, run `git diff --staged` and scan for keys. Also scan the
  commits about to be pushed (`git diff origin/main..HEAD`), since staged changes
  are usually already committed by then. Look for `sk-ant-`, `AIza`, and
  `*_API_KEY=` lines with a value.
