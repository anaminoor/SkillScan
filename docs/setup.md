# Setup and the job index

Back to the [README](../README.md).

## Setup (Windows)

```powershell
git clone <repo-url> SkillScan
cd SkillScan
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
copy .env.example .env
```

`requirements-dev.txt` is the app's `requirements.txt` plus the test tools (pytest, PyYAML);
the Docker image installs only `requirements.txt`. Every version is pinned to the ones the
tests pass with on Python 3.13.

Then build the embedding model once. This step alone needs torch, so it has its own
requirements file; the app never imports them:

```powershell
pip install --index-url https://download.pytorch.org/whl/cpu torch==2.15.0
pip install -r requirements-export.txt
python backend/scripts/export_onnx.py
```

It downloads `sentence-transformers/all-MiniLM-L6-v2` (or uses the Hugging Face cache),
exports its transformer to `models/all-MiniLM-L6-v2-onnx/model.onnx` (86 MB, gitignored)
with the model's own `tokenizer.json`, and checks a few texts against the original, failing
if any cosine is below 0.99999. `backend/embedder.py` then does what sentence-transformers
did: the same tokenizer, cut at 256 tokens, mean pooling over the real tokens, L2
normalisation. You can uninstall torch afterwards.

Open `.env` and pick an LLM provider with `LLM_PROVIDER`. Only the provider named there
is ever called; the code for the others stays unused.

| `LLM_PROVIDER` | Needs | Notes |
|---|---|---|
| `groq` (in `.env.example`) | `GROQ_API_KEY`; optional `GROQ_MODEL` (`openai/gpt-oss-120b`), `GROQ_REASONING_EFFORT` (`medium`), `GROQ_TPM` (`8000`) | The main provider. One model does both jobs, with strict structured output (the reply is decoded to fit the schema). See [Groq's limits](how-it-works.md#groqs-limits). |
| `mock` (default with no `.env`) | nothing | Returns canned JSON; used by the tests and the demo. |
| `gemini` | `GEMINI_API_KEY`, `GEMINI_MODEL`; optional `GEMINI_MODEL_FAST`, `GEMINI_THINKING_FAST`, `GEMINI_MODEL_FALLBACK` | A Flash model (`GEMINI_MODEL`, such as `gemini-3.8-flash`) rewrites bullets. A Flash-Lite model (`GEMINI_MODEL_FAST`, `gemini-3.5-flash-lite` by default) extracts skills, thinking as little as `GEMINI_THINKING_FAST` says (`minimal` by default). Read [Privacy](privacy.md) before using the free tier. |
| `claude` | `ANTHROPIC_API_KEY`, `CLAUDE_MODEL`, `CLAUDE_MODEL_FAST` | Needs paid API credits. |

A value in `.env` beats an environment variable of the same name, so an old key set in your
shell or Windows settings cannot shadow it. Without a `.env` (as on a host), the real
environment variables are used.

Then start the server:

```powershell
uvicorn backend.main:app --reload
```

Open http://127.0.0.1:8000 and upload a resume, or click "Try sample data" (no key needed).

At startup the server opens the job index and loads the embedding model, so the
first analysis does not wait for them. It logs how long that took, for example
`startup took 4.8s: loaded the embedding model and a job index of 46 jobs` (4-11 s to ready on
this machine; 17-42 s with torch).

Run the tests with `pytest`. They use the `mock` provider only, so no key or network is needed.

## Job index

The repo ships 46 sample job postings in `backend/data/jobs.json`: fictional companies,
written for this project, not live listings. Build the search index, then rank it against a resume file:

```powershell
python backend/scripts/seed_jobs.py
python backend/scripts/try_retriever.py path\to\resume.pdf
```

It needs the exported embedding model (see [Setup](#setup-windows)). Retrieval runs
on your machine and makes no LLM call.

Seeding also extracts each job's required skills, with an importance of high,
medium or low, and stores them with the job. That is one LLM call per job (46 for
the sample set), to the fast model (`GROQ_MODEL`, `CLAUDE_MODEL_FAST` or `GEMINI_MODEL_FAST`), the
same one that reads a resume or a pasted job. A job the LLM cannot read falls back
to keyword matching. Stored skills are keyed by model, so after a change of fast
model a new run asks again rather than reuse the old model's answers.

- `--no-llm` uses keyword matching only.
- `--delay 7` pauses between calls, to stay under a rate limit.
- `--fresh` asks the LLM about every job again.

When Gemini is busy (HTTP 429 or 503, or a timeout), a call is retried up to 4
times, waiting about 2, 4, 8 and 16 seconds, or longer if Google asks for it. If
the model is still overloaded or rate-limited, its fallback is tried once:
`GEMINI_MODEL` for skill extraction, `GEMINI_MODEL_FALLBACK` (if set) for rewrites. A job that still fails is skipped for now and keeps keyword skills; after 3
such jobs in a row, the rest of the run is skipped too. Errors that waiting cannot
fix (HTTP 400, 401, 403 or 404: a bad key or model name) are not retried, and
after 3 in a row the run uses keyword matching only.

A run asks the LLM only about jobs it has not done yet with the same provider and
model, so run the same command again later to finish the skipped jobs. Changing
`LLM_PROVIDER` or the model makes the next run ask about every job again.

To load your own postings from a CSV or JSON file (for example a Kaggle dataset),
map its columns:

```powershell
python backend/scripts/seed_jobs.py --source postings.csv --map "title=Job Title" --map company=Company --map "description=Job Description" --limit 500
```

## Analysis

```powershell
python backend/scripts/try_analyzer.py path\to\resume.pdf
```

This prints each job's score and its matched, partial and missing skills. It never
prints the resume text.
