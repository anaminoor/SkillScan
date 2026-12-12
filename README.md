# SkillScan

See which skills your resume is missing for the jobs you want.

SkillScan parses a resume, retrieves relevant job descriptions with embeddings,
and shows skill gaps and tailored bullet suggestions in a dark "Terminal Radar" UI.

## Status

**The UI is built and currently runs on mock data (`mock_data.json`).**
The full analysis runs from the command line and through the API
(`POST /api/analyze`), but the UI does not call the API yet, so nothing you upload
in the browser is analysed. The "Use sample data" button loads the mock results.

- [x] Phase 1: project scaffold (FastAPI app, config, tests)
- [x] Phase 2: dark UI: upload screen, ranked job cards, match rings, GAPS / MATCHED / BULLETS tabs
- [x] Phase 3: skill radar, resume vs JD diff, bullet rewriter (on mock data)
- [x] Resume parser, skills taxonomy and skill extraction (`parser.py`, `schemas.py`)
- [x] Job seed data and embedding retriever (ChromaDB)
- [x] LLM provider layer (`backend/llm.py`: Claude, Gemini, mock)
- [x] LLM skill-gap analysis and bullet suggestions (analyzer)
- [x] Phase 7: the analysis API, with streamed progress, a deadline and rate limiting
- [ ] Connect the UI to the real backend
- [ ] Evaluation against labeled resume/JD pairs
- [ ] Deployment

## Planned features

Shown in the UI today (with mock data):

- **Match score ring**: a 0-100 score per job, colour-coded green / amber / red (see [How scoring works](#how-scoring-works)).
- **Skill radar chart**: your skills against the skills the selected job requires.
- **Resume vs JD diff**: matched phrases highlighted on both sides, missing requirements underlined in red on the job side.
- **Bullet rewriter**: original vs suggested bullet, with copy and accept/reject.

Still to come: wiring all of the above to real data from the backend.

**Rule for suggestions:** suggested bullets only reword content that is already
on your resume. They never invent experience.

## Tech stack

- Python, FastAPI
- sentence-transformers (embeddings) and ChromaDB (vector store)
- An LLM for skill extraction and bullet suggestions: Claude API or Gemini API, chosen with `LLM_PROVIDER`; a `mock` provider needs no key
- Plain HTML/CSS/JS with Chart.js (vendored in `frontend/vendor/`)

## Setup (Windows)

```powershell
git clone <repo-url> SkillScan
cd SkillScan
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
```

Open `.env` and pick an LLM provider with `LLM_PROVIDER`:

| `LLM_PROVIDER` | Needs | Notes |
|---|---|---|
| `mock` (default) | nothing | Returns canned JSON; used by the tests and the demo. |
| `gemini` | `GEMINI_API_KEY`, `GEMINI_MODEL`; optional `GEMINI_MODEL_FALLBACK` | Use a Flash model, such as `gemini-3.8-flash`, and a Flash-Lite model as the fallback. Read [Privacy](#privacy) before using the free tier. |
| `claude` | `ANTHROPIC_API_KEY`, `CLAUDE_MODEL`, `CLAUDE_MODEL_FAST` | Needs paid API credits. |

A value in `.env` beats an environment variable of the same name, so an old key set in your
shell or Windows settings cannot shadow it. Without a `.env` (as on a host), the real
environment variables are used.

Then start the server:

```powershell
uvicorn backend.main:app --reload
```

Open http://127.0.0.1:8000 and click "Use sample data".

Run the tests with `pytest`. They use the `mock` provider only, so no key or network is needed.

## Job index

The repo ships 46 sample job postings in `backend/data/jobs.json` (all companies
are fictional). Build the search index, then rank it against a resume file:

```powershell
python backend/scripts/seed_jobs.py
python backend/scripts/try_retriever.py path\to\resume.pdf
```

The first run downloads the embedding model (`all-MiniLM-L6-v2`). Retrieval runs
on your machine and makes no LLM call.

Seeding also extracts each job's required skills, with an importance of high,
medium or low, and stores them with the job. That is one LLM call per job (46 for
the sample set). A job the LLM cannot read falls back to keyword matching.

- `--no-llm` uses keyword matching only.
- `--delay 7` pauses between calls, to stay under a rate limit.
- `--fresh` asks the LLM about every job again.

When Gemini is busy (HTTP 429 or 503, or a timeout), a call is retried up to 4
times, waiting about 2, 4, 8 and 16 seconds, or longer if Google asks for it. If
the model is still overloaded or rate-limited, `GEMINI_MODEL_FALLBACK` is tried
once. A job that still fails is skipped for now and keeps keyword skills; after 3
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

## API

Start the server with `uvicorn backend.main:app`, then:

```powershell
curl.exe -F "resume=@path\to\resume.pdf" http://127.0.0.1:8000/api/analyze
```

`POST /api/analyze` takes a multipart form:

| Field | |
|---|---|
| `resume` | Required. A PDF, DOCX or .txt file, up to 5 MB. |
| `jd_text` | Optional. A pasted job description (up to 50,000 characters). It is scored against the resume alongside the indexed jobs, as job `pasted`. |

The answer is JSON shaped like `mock_data.json`, plus `notices`: what the user
should know about how the result was made, each with a `code` and a `message`.

| Notice code | Meaning |
|---|---|
| `skills_by_keyword` | The LLM could not be used, so skills were found by keyword matching. |
| `rewrites_unavailable` | Bullets are shown as written. |
| `deadline` | The analysis passed its time limit (`ANALYZE_DEADLINE_SECONDS`, 90 by default) and finished without the LLM. |
| `fallback_model` | Gemini's main model was busy, so `GEMINI_MODEL_FALLBACK` was tried. |

Send `Accept: text/event-stream` to get progress as server-sent events while it
runs: `step` events ("extracting skills... 14 found", "scanning 46 jobs..."),
`notice` events ("Gemini busy, retrying (2/4)..."), then one `result` event with
the JSON above, or an `error` event.

Errors are JSON, `{"error": "a message for people", "code": "..."}`:

| Status | Code | When |
|---|---|---|
| 400 | `resume_required`, `bad_request` | No resume, or an unreadable form. |
| 413 | `too_large` | A file over 5 MB, or a job description over the limit. |
| 415 | `unsupported_type`, `bad_request` | Not a PDF, DOCX or .txt file, or not a multipart form. |
| 422 | `scanned_pdf`, `password_protected`, `empty`, `no_text`, `unreadable` | The file has no readable text. |
| 429 | `rate_limited` | More than `RATE_LIMIT_PER_MINUTE` analyses (5 by default) from one IP in a minute. `Retry-After` says when to try again. |
| 503 | `no_jobs`, `index_unavailable` | No job index to compare against. |
| 500 | `internal` | Anything else. |

The rate limit is kept per process and keyed by the client's IP address as the
server sees it. Behind a proxy, every client may share the proxy's address.
Browser pages from other origins may call the API only if listed in
`CORS_ORIGINS`.

### How scoring works

Embedding similarity only picks the 10 jobs to analyse; it is never shown as a
score. The score is the weighted share of a job's required skills that the resume
has, and computing it needs no LLM call:

| Importance | Weight |
|---|---|
| high | 3 |
| medium | 2 |
| low | 1 |

A skill you have counts in full. A related skill counts half: PyTorch earns half
of Deep Learning, though not the other way round. The map is the `related` field
in `backend/data/skills.json`.

A skill your resume only describes as new to you also counts half ("learning
Docker", "familiar with AWS", "exploring LangChain", "Rust (basic)"), and earns
no related credit. If it also appears without such wording, for example in a
project bullet or a plain skills list, it counts in full. These are fixed rules in
`backend/proficiency.py`; they will miss some phrasings, and they do not read
negations such as "no experience with AWS".

For example, a job asking for Python (high), Docker
(medium) and Redis (low) scores 3 out of 6 = 50 for a resume with only Python.
Missing skills of high importance are listed as critical gaps.

### How bullet suggestions are checked

The LLM is asked to reword your own bullets, and every suggestion is then checked
in code. It is rejected if it adds a number, a skill or any new word beyond small
connectors and a few equivalent verbs (such as built/developed or cut/reduced), or
drops a word that limits the claim ("helped", "learning", "student project",
"not"). The one exception is a skill named on the heading of the bullet's own
project or job: under "Sales Data Analysis (Python, Pandas)", a bullet may say it
used Python and Pandas. A skill from another project or the skills section may
not be added. It is also rejected if it states as done what the original only
gives as an aim: "used augmentation to improve accuracy" may not become "improved
accuracy", unless the original gives the result ("by 40%").

A rejected suggestion is asked for once more, then the original is kept. A
suggestion that only swaps a verb for its equivalent ("Analyzed" to "Examined") is
not shown: the bullet is labelled as already relevant. The checks cannot catch
every change of meaning from reordering words, so compare each suggestion with the
original before using it.

## Privacy

- SkillScan processes resumes in memory. It never stores or logs resume text, and
  the job index holds job postings only. Uploads to the API are read into memory
  and never written to a temporary file. Progress events and error responses never
  contain resume text. The result does, because it returns your own resume text and
  bullets to you for the diff view.
- **With `LLM_PROVIDER=claude` or `gemini`, resume text is sent to that provider**:
  the text (up to 30,000 characters) to extract skills, and selected bullet points
  to reword them. The provider's own data terms apply.
- **Do not use real resumes with Gemini's free tier.** Google's
  [terms for unpaid services](https://ai.google.dev/gemini-api/terms) allow it to use
  what you send to improve its products, and human reviewers may read it.
- The provider SDKs obey the environment variables `GOOGLE_GEMINI_BASE_URL` and
  `ANTHROPIC_BASE_URL`. If one is set, your resume text **and API key** go to that
  address instead of Google or Anthropic. Check that you recognise it, or unset it.
- With `LLM_PROVIDER=mock`, no resume text leaves your machine.

## Screenshots

_Coming soon. Images will go in `docs/screenshots/`._
