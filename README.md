# SkillScan

See which skills your resume is missing for the jobs you want.

SkillScan parses a resume, retrieves relevant job descriptions with embeddings,
and shows skill gaps and tailored bullet suggestions in a dark "Terminal Radar" UI.

## Status

**A multi-page site on the real analysis.** Upload a resume (and, optionally, paste
one job to target) on the Scan page; it streams the server's progress, then opens
the ranked results, each job's detail page and a skill roadmap across all of them.
"Try sample data" loads the mock results (`mock_data.json`) and needs no API key;
the navbar badge says LIVE or MOCK DATA.

- [x] Phase 1: project scaffold (FastAPI app, config, tests)
- [x] Phase 2: dark UI: upload screen, ranked job cards, match rings, GAPS / MATCHED / BULLETS tabs
- [x] Phase 3: skill radar, resume vs JD diff, bullet rewriter (on mock data)
- [x] Resume parser, skills taxonomy and skill extraction (`parser.py`, `schemas.py`)
- [x] Job seed data and embedding retriever (ChromaDB)
- [x] LLM provider layer (`backend/llm.py`: Claude, Gemini, mock)
- [x] LLM skill-gap analysis and bullet suggestions (analyzer)
- [x] Phase 7: the analysis API, with streamed progress, a deadline and rate limiting
- [x] Phase 8: the UI on the real backend: live progress log, errors with next steps, notices, a targeted job
- [x] Multi-page UI: home, scan, results, job detail, roadmap, job browser and about pages on a hash router
- [ ] Evaluation against labeled resume/JD pairs
- [ ] Deployment

## Features

The site has seven pages, on one HTML page with a small hash router (no framework,
no build step):

| Page | Address | What it shows |
|---|---|---|
| Home | `#/` | The animated radar, the most requested skills, how it works, the features, a tour of the pages, who it's for, privacy, an FAQ. |
| Scan | `#/scan` | Upload, an optional job to target, and the live progress log; beside it, tips and what happens during a scan. |
| Results | `#/results` | Best match, average score, top gaps, the ranked job cards, and next steps. |
| Job detail | `#/job/<id>` | Score ring, radar, matched / half-credit / missing skills, bullet rewriter, diff, previous / next job. |
| Roadmap | `#/roadmap` | Missing skills across all analysed jobs, ranked by how many need them, weighted by importance; the skills you already have. |
| Jobs | `#/jobs` | The most requested skills and the jobs per role (bars that filter), then every indexed job, with search and role and skill filters; your score on the ones a scan ranked. |
| About | `#/about` | How scoring works, the pipeline from file to report, the never-invent rule, privacy, the stack. |

Results live in the open tab's memory, shared by its pages; a page that needs them
before a scan says "Run a scan first", with a picture of what it will show. A navbar (with a menu on phones), a footer
status bar (backend, jobs indexed, AI provider and models, version) and keyboard
shortcuts are on every page: `/` searches the jobs, `n` starts a new scan, `Esc`
closes the menu. Sections and cards rise into view as you scroll, pictures of the
pages pop up and straighten as they scroll in (scroll-driven CSS), scores count up
as their rings fill, and the active page's underline slides along the navbar; all
of it stops when the system asks for reduced motion. All text meets WCAG AA contrast.

- **Live progress log**: the server's real steps ("extracting skills... 16 found"), its retries and
  fallbacks, and a clock that keeps moving while the AI thinks. Errors show in the same log with
  what to do next (choose another file, try again, or use the sample data).
- **Target a specific job**: paste a job description and it is scored as its own match, pinned
  first and labelled [ YOUR JOB ].
- **Notices**: a small banner says when a result was made without the AI (skills by keyword,
  bullets as written, time limit reached) or with the fallback model.
- **Phone-sized screens**: summaries come before lists, a job's score panel and radar before its
  skills, and the results list shows its top 3 until you tap "Show all".
- **Skill roadmap**: each missing skill as a card ("needed by 5 of 11 jobs"), with its jobs and
  a next step, filterable by importance; computed in the browser from the result.
- **Match score ring**: a 0-100 score per job, colour-coded green / amber / red (see [How scoring works](#how-scoring-works)).
- **Skill radar chart**: your skills against the skills the selected job requires.
- **Resume vs JD diff**: matched phrases highlighted on both sides, missing requirements underlined in red on the job side.
- **Bullet rewriter**: original vs suggested bullet, with copy and accept/reject. Each bullet is
  labelled REWORDED, ALREADY RELEVANT (only a word swap was possible) or KEPT AS WRITTEN.

**Rule for suggestions:** suggested bullets only reword content that is already
on your resume. They never invent experience.

## Tech stack

- Python, FastAPI
- sentence-transformers (embeddings) and ChromaDB (vector store)
- An LLM for skill extraction and bullet suggestions: Claude API or Gemini API, chosen with `LLM_PROVIDER`; a `mock` provider needs no key
- Plain HTML/CSS/JS with a small hash router and Chart.js (vendored in `frontend/vendor/`); no framework, no build step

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
| `gemini` | `GEMINI_API_KEY`, `GEMINI_MODEL`; optional `GEMINI_MODEL_FAST`, `GEMINI_THINKING_FAST`, `GEMINI_MODEL_FALLBACK` | A Flash model (`GEMINI_MODEL`, such as `gemini-3.8-flash`) rewrites bullets. A Flash-Lite model (`GEMINI_MODEL_FAST`, `gemini-3.5-flash-lite` by default) extracts skills, thinking as little as `GEMINI_THINKING_FAST` says (`minimal` by default). Read [Privacy](#privacy) before using the free tier. |
| `claude` | `ANTHROPIC_API_KEY`, `CLAUDE_MODEL`, `CLAUDE_MODEL_FAST` | Needs paid API credits. |

A value in `.env` beats an environment variable of the same name, so an old key set in your
shell or Windows settings cannot shadow it. Without a `.env` (as on a host), the real
environment variables are used.

Then start the server:

```powershell
uvicorn backend.main:app --reload
```

Open http://127.0.0.1:8000 and upload a resume, or click "Use sample data" (no key needed).

At startup the server opens the job index and loads the embedding model, so the
first analysis does not wait for them. It logs how long that took, for example
`startup took 37.0s: loaded the embedding model and a job index of 46 jobs`
(most of it reading the model from disk the first time).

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
the sample set), to the fast model (`CLAUDE_MODEL_FAST` or `GEMINI_MODEL_FAST`), the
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
| `deadline` | The analysis passed its time limit (`ANALYZE_DEADLINE_SECONDS`, 120 by default) and finished without the LLM. |
| `fallback_model` | A Gemini model stayed busy or rate-limited, so its fallback was tried (`GEMINI_MODEL` for skill extraction, `GEMINI_MODEL_FALLBACK` for rewrites). |

An analysis makes two to four LLM calls: the resume's skills and the pasted job's
skills (if any), at the same time on the fast model, then the bullet rewrites on the
main model (asked once more for any that came back unchanged). In testing,
`gemini-3.5-flash-lite` read skills in about 2-6 seconds, where `gemini-3.8-flash`
took 30 seconds or more at busy times; a whole analysis with a pasted job took
18 to 30 seconds. A run that reaches the time limit still returns, with its notices.

On Gemini's free tier, `gemini-3.8-flash` allowed 20 requests a day (the limit
Google reported in December 2026). Once they are used, rewrites come from
`GEMINI_MODEL_FALLBACK` until the quota resets, and the result says so.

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

Two small endpoints feed the pages. Neither carries resume data or keys:

| Endpoint | Returns |
|---|---|
| `GET /api/status` | `status`, `version`, `jobs_indexed`, `index` (`ok`, `needs_rebuild` or `unavailable`), `provider`, `models` (names by role: `main`, `fast`, `fallback`), `embedding_model`. |
| `GET /api/jobs` | `count` and `jobs`: each job's `job_id`, `title`, `company`, `location` and `required_skills` (no descriptions). 503 `index_unavailable` if the index cannot be read. |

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
- The analysis result, including your resume text, is returned only to you, the
  uploader, and is never stored: not on the server, and not in your browser beyond
  the open tab's memory (never in cookies, local or session storage, or the URL).
  A reload forgets it.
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

A live analysis of a fictional resume with Gemini, with a pasted job pinned first as
[ YOUR JOB ]. The banner says an AI model was busy that day, so the fallback model
was tried.

The home page:

![Home: the hero with the logo, the tagline "Find the gap. Close it.", the Start scan and Try sample data buttons, and the radar with skill blips](docs/screenshots/home.png)

The live progress log on the Scan page, with a pasted job description to target:

![Scan page: the resume loaded, a pasted job description and the progress log mid-run](docs/screenshots/desktop-progress.png)

Results: the best match, average score, top gaps across jobs, and the ranked jobs:

![Results: summary tiles and ranked job cards, the pasted job first](docs/screenshots/desktop-results.png)

A job's detail page: score, skill radar, missing and matched skills, and a reworded bullet:

![Job detail: score ring, stats, radar, missing skills with suggestions, matched skills and a reworded bullet](docs/screenshots/job-detail.png)

The roadmap: the skills to close the gap across all analysed jobs:

![Roadmap: skills you already have, then gap cards ranked by importance weight, each with its jobs and a next step](docs/screenshots/roadmap.png)

On a phone, summaries and the job's score come before the lists:

<img src="docs/screenshots/mobile-results.png" width="300" alt="Phone results: the fallback notice, best match, average score, jobs ranked and top gaps">
<img src="docs/screenshots/mobile-job.png" width="300" alt="Phone job detail: the pasted job's score panel and skill radar">
