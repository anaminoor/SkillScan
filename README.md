# SkillScan

See which skills your resume is missing for the jobs you want.

**Live: https://skillscan-os1h.onrender.com** (Render's free plan). The first visit after 15
quiet minutes may take about a minute while the server wakes up; after that a scan takes
2–8 seconds. No resume handy? Press "Try sample data".

![SkillScan's home page: the headline "Find the gap. Close it.", the Try sample data and Start scan buttons, and the radar with skill blips such as Python, SQL and Docker](docs/screenshots/home.png)

SkillScan parses a resume, retrieves relevant job descriptions with embeddings and
keyword matching, and shows skill gaps and tailored bullet suggestions in a dark
"Terminal Radar" UI. A scan uses no AI at all and takes 2–8 seconds on the live site
(under a second on a laptop); an LLM is asked only when you press "Tailor my bullets" on a
job, and only that job's 1-3 bullets are sent.

Where the numbers come from: scan times marked *live* were measured on the live site; the
memory figures, the laptop timings and the evaluation were measured on the developer's
laptop. The evaluation depends only on the code, the model, the jobs and the labels, so it
is the same on the live site.

## Status

**The UI runs the real analysis.** Upload a resume (and, optionally, paste one job
to target) and the page streams the server's progress, then shows the ranked
results. "Try sample data" loads the mock results (`mock_data.json`) and needs
no API key; the header badge says LIVE or MOCK DATA.

The site is one HTML page with a hash router: Home, Scan, Results, Job Detail,
Roadmap, Jobs and About (see `DESIGN.md`). Results stay in the open tab only,
never in browser storage, and "Download PDF" builds the report as a PDF in the
browser.

- [x] Phase 1: project scaffold (FastAPI app, config, tests)
- [x] Phase 2: dark UI: upload screen, ranked job cards, match rings, GAPS / MATCHED / BULLETS tabs
- [x] Phase 3: skill radar, resume vs JD diff, bullet rewriter (on mock data)
- [x] Resume parser, skills taxonomy and skill extraction (`parser.py`, `schemas.py`)
- [x] Job seed data and embedding retriever (ChromaDB)
- [x] LLM provider layer (`backend/llm.py`: Groq, Claude, Gemini, mock)
- [x] LLM skill-gap analysis and bullet suggestions (analyzer)
- [x] Phase 7: the analysis API, with streamed progress, a deadline and rate limiting
- [x] Phase 8: the UI on the real backend: live progress log, errors with next steps, notices, a targeted job
- [x] Phase 10: retrieval evaluation on labeled resumes; negation handling and hybrid retrieval ([Evaluation](#evaluation))
- [x] Multi-page site: Home, Scan, Results, Job Detail, Roadmap, Jobs (GET /api/jobs), About, 404; downloadable report
- [x] Signature animations: boot intro, live scan radar on the real progress events, score reveal, page transitions, card tilt
- [x] Fast scans: no LLM call in a scan; bullets are tailored per job on request (`POST /api/rewrite`)
- [x] Deployment prep: Dockerfile (model and index built in), rate limits behind a proxy, a daily rewrite cap, memory measured, hosts compared (see [Deployment](#deployment))
- [x] Small memory: embeddings run on ONNX Runtime, not torch: about 245 MB at peak instead of 590 MB ([Memory](#memory))
- [ ] Deployment

## Features

- **Live progress log and radar**: the server's real steps ("extracting skills... 16 found"). A
  scan takes a few seconds live (under one on a laptop), so the radar replays those real events at a watchable pace, for
  at most 2 seconds after the result; Skip or Esc opens the results at once. Errors show in the
  log with what to do next (choose another file, try again, or use the sample data).
- **Target a specific job**: paste a job description and it is scored as its own match, pinned
  first and labelled [ YOUR JOB ].
- **Results and Job Detail**: a summary (best and average score, top gaps) over ranked job
  cards; each card opens the job's own page, with previous / next in rank order.
- **Roadmap**: every missing skill across your matched jobs, ranked by how many jobs need it,
  then by importance.
- **Jobs**: browse the whole job index with search, location and skill filters and sorting;
  jobs from your scan show their score.
- **Download PDF**: an A4 report of the scan, made in your browser and saved as
  `SkillScan_Report_YYYY-MM-DD.pdf`: a summary, the top 5 jobs with their gaps and how to close
  them, the bullets you tailored, and the roadmap. Nothing is sent to the server and the full
  resume text is left out. The PDF library loads only when you press the button.
- **Phone-sized screens**: every page fits a 420px-wide screen, with a menu button for the
  navigation.
- **Match score ring**: a 0-100 score per job, colour-coded green / amber / red (see [How scoring works](#how-scoring-works)).
- **Skill radar chart**: your skills against the skills the selected job requires.
- **Resume vs JD diff**: matched phrases highlighted on both sides, missing requirements underlined in red on the job side.
- **Bullet rewriter**: Job Detail shows the job's 1-3 most relevant bullets as written, and
  "Tailor my bullets" asks the AI to reword them for that job (`POST /api/rewrite`). Then:
  original vs suggested bullet, with copy and accept/reject. Each bullet is labelled REWORDED,
  ALREADY RELEVANT (only a word swap was possible) or KEPT AS WRITTEN. The answer is kept in
  the tab's memory, so a job is never asked twice. If the AI is busy or rate-limited, only
  that panel says so, with a Retry button; the rest of the page keeps working.
  In demo mode (`LLM_PROVIDER=mock`) the button shows **Example output** instead: real Groq
  rewrites of the fictional sample resume's bullets for the 10 jobs that best fit it, saved
  in `frontend/data/example_rewrites.json` after passing the checks. It makes no API call.

**Rule for suggestions:** suggested bullets only reword content that is already
on your resume. They never invent experience.

## Tech stack

- Python, FastAPI
- all-MiniLM-L6-v2 embeddings, run with ONNX Runtime (no torch at run time), and ChromaDB (vector store)
- An LLM for bullet suggestions (and, in `seed_jobs.py`, job skills): Groq (`openai/gpt-oss-120b`) by default, or the Claude or Gemini API, chosen with `LLM_PROVIDER`; a `mock` provider needs no key. Scans use the skills taxonomy instead.
- Plain HTML/CSS/JS with Chart.js and, for the PDF report, jsPDF 4.2.1 (MIT) with the
  DejaVu Sans font (cut to Latin, Greek, Cyrillic and common symbols), all vendored in
  `frontend/vendor/` with their licences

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
| `groq` (in `.env.example`) | `GROQ_API_KEY`; optional `GROQ_MODEL` (`openai/gpt-oss-120b`), `GROQ_REASONING_EFFORT` (`medium`), `GROQ_TPM` (`8000`) | The main provider. One model does both jobs, with strict structured output (the reply is decoded to fit the schema). See [Groq's limits](#groqs-limits). |
| `mock` (default with no `.env`) | nothing | Returns canned JSON; used by the tests and the demo. |
| `gemini` | `GEMINI_API_KEY`, `GEMINI_MODEL`; optional `GEMINI_MODEL_FAST`, `GEMINI_THINKING_FAST`, `GEMINI_MODEL_FALLBACK` | A Flash model (`GEMINI_MODEL`, such as `gemini-3.8-flash`) rewrites bullets. A Flash-Lite model (`GEMINI_MODEL_FAST`, `gemini-3.5-flash-lite` by default) extracts skills, thinking as little as `GEMINI_THINKING_FAST` says (`minimal` by default). Read [Privacy](#privacy) before using the free tier. |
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

The repo ships 46 sample job postings in `backend/data/jobs.json` (all companies
are fictional). Build the search index, then rank it against a resume file:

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

## Evaluation

`eval/` measures how well retrieval ranks the 46 jobs against 12 labeled resumes.
It runs offline (no API key, no network); it needs the job index and the exported
embedding model.

```powershell
.venv\Scripts\python.exe eval\run_eval.py --show-top 5
```

- `eval/resumes/`: 12 fictional resumes (ML, NLP, frontend, mobile, DevOps, data analysis,
  embedded, security, game dev, Java backend, two generalist students) in varied styles,
  including hedged skills and "no experience with X".
- `eval/labels.json`: for each resume, the jobs that fit, 2 (strong) or 1 (partial).
  The rules, and the log for any later correction, are in `eval/LABELING.md`. The labels
  were frozen before any results were read.
- `eval/results/`: `baseline.*` is the first run, `negation_hybrid.*` the run after changes
  1 and 2 below, and `taxonomy_jobs.*` the run after change 4. Each run is saved as text and
  as JSON.

Metrics: **nDCG@5**, which is graded (a strong fit counts three times a partial one).
**P@5** is the share of the top 5 that fit at all. **R@10** is the share of fitting jobs
in the top 10. **MRR** is the mean of 1 / rank of the first strong fit.

### Results (means over 12 resumes)

| Method | nDCG@5 | P@5 | R@10 | MRR |
|---|---|---|---|---|
| Baseline: embeddings | 0.762 | 0.533 | 0.827 | 0.839 |
| Baseline: keywords (taxonomy skill overlap) | 0.851 | 0.633 | 0.844 | 0.870 |
| 1. + negation: embeddings | 0.786 | 0.567 | 0.827 | 0.840 |
| 1. + negation: keywords | 0.851 | 0.633 | 0.844 | 0.863 |
| 2. Hybrid: reciprocal rank fusion of both (k=60, equal weights) | 0.843 | 0.633 | **0.894** | 0.868 |
| 3. Final order, embeddings top 10 re-sorted by skill score | 0.843 | 0.650 | 0.827 | 0.826 |
| 3. Final order, hybrid top 10 re-sorted by skill score (the app before) | 0.870 | 0.683 | 0.894 | 0.829 |
| 4. + taxonomy from the jobs' stored skills: keywords | 0.900 | 0.683 | 0.844 | 0.882 |
| 4. + taxonomy: hybrid | 0.855 | 0.650 | 0.902 | 0.873 |
| 4. + taxonomy: hybrid top 10 re-sorted by skill score (**the app now**) | **0.916** | **0.700** | **0.902** | **0.903** |

1. **Negation.** "No experience with React" no longer counts as React. This applies in skill
   extraction (LLM and keyword), keyword matching, scoring and the text that is embedded.
   Only one resume says so (`generalist_student_b`). Its embedding nDCG@5 rose from 0.000 to
   0.289, and its first strong fit moved from rank 16 to 12. Its keyword ranking moved that
   job from rank 3 to 4, which is the small MRR drop in the keyword row.
2. **Hybrid.** The rule set in advance was to use the hybrid only if its mean R@10 beat
   embeddings alone. It did, 0.894 against 0.827, so the app now retrieves with it.
   Two resumes got worse:
   - `ml_student`: R@10 fell from 0.70 to 0.60, nDCG@5 from 1.000 to 0.922 and P@5 from 1.0 to 0.8.
   - `security_student`: nDCG@5 fell from 0.659 to 0.530. Its strong fit, IT Support
     Technician, dropped from rank 2 to 4 (MRR 0.50 to 0.25), because the keyword ranking
     places it 9th.
3. **Re-sorting by skill score** is what the app does to the retrieved top 10. It helps
   nDCG@5 and P@5, but it lowers MRR. On `nlp_engineer` it puts ML Engineer Intern above
   NLP Engineer, so nDCG@5 falls from 0.888 to 0.616. This step was measured, not changed.
4. **Taxonomy from the jobs' stored skills.** A scan no longer asks an LLM, so resume and
   pasted-job skills come from the taxonomy alone. It gained the 49 skills the indexed jobs
   store that it lacked (such as Model Evaluation, Vector Databases, Data Cleaning), with
   common aliases; five more stored names became aliases of other skills ("Time series
   analysis", "Web APIs"). Job skills are read under the taxonomy's names when scored, so
   the index was not rebuilt. The aliases came from the job skills and common usage; the
   eval resumes were not consulted. Embeddings are unchanged. The final order improved on
   nDCG@5 (0.870 to 0.916), P@5, R@10 and MRR (0.829 to 0.903), most on `nlp_engineer`
   (nDCG@5 0.616 to 0.958) and `security_student` (0.595 to 0.797). One resume got worse:
   `frontend_dev`, nDCG@5 1.000 to 0.958.

### Limitations

- **Small and synthetic.** There are 12 fictional resumes and 46 made-up job postings. One
  resume moves a mean by up to about 0.08, so treat the numbers as directional.
- **AI-drafted labels.** The labels were drafted by an AI assistant from the resume and job
  text, then reviewed and edited resume by resume by the project owner.
- **Labels favour skill-based methods.** Labels rest partly on counting how many of a job's
  listed Requirements a resume meets. That favours the keyword and skill-score methods over
  embeddings, and part of the hybrid's gain may come from this rather than from better matching.
- **One embedding model** (all-MiniLM-L6-v2), with no tuning of the fusion constant or the
  weights. They were fixed before the run, so nothing was fitted to the eval set.
- **The skills list was built from the eval's own jobs.** Change 4 added to the taxonomy every
  skill stored for the 46 indexed jobs, and those are the same 46 jobs the eval ranks. The eval
  resumes were not consulted, but the taxonomy now covers these jobs' wording better than it
  would cover new postings, so part of change 4's gain may not carry over to other job data.
- **Keyword skill extraction**, as the app itself now uses: the eval measures exactly what a
  scan does.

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

The answer is JSON shaped like `mock_data.json`. A scan makes **no LLM call**: the resume's
and the pasted job's skills come from the skills taxonomy (`backend/data/skills.json`), then
the hybrid retrieval and the skill score rank the jobs. Each job comes with its 1-3 most
relevant bullets as written (`"status": "original"`), each with the skills named on its own
project's heading (`project_skills`), ready for `POST /api/rewrite`. Missing skills come with
a generic tip. `notices` is kept for clients and is empty for a scan.

*Live* (24 December 2026, Render's free plan, the server awake), a scan of the fictional
`eval/resumes/ml_student.txt` took 2.1 s (3 runs), 2.6 s with a 3,000-character pasted
job, and a fictional 5,000-character resume (about two pages) took 7.4 s (2 runs).

*On the developer's laptop*, over 7 runs of the same resume through the API (embedding model
already loaded), a scan took 0.15-0.17 s median with ONNX Runtime (0.21 s with torch; see
[Memory](#memory)). With the LLM in the scan, as it once was, it took 13.5 s.

Send `Accept: text/event-stream` to get progress as server-sent events while it
runs: `step` events ("extracting skills... 14 found", "scanning 46 jobs..."), then one
`result` event with the JSON above, or an `error` event. A `step` event also gives its
`stage` (`parse`, `skills`, `pasted`, `jobs`, `analyze`) and, where it has one, its
`count`: `{"message": "scanning 46 jobs...", "stage": "jobs", "count": 46}`. The Scan
page's live radar is drawn from these alone.

`POST /api/rewrite` tailors one job's bullets. It takes JSON with only what that needs:

```json
{"job_id": "ml-eng-intern", "title": "ML Engineer Intern", "skills": ["Python", "PyTorch"],
 "bullets": [{"text": "Built an image classifier using PyTorch", "project_skills": ["PyTorch"]}]}
```

`skills` are the job's skills that the resume covers; `bullets` are 1 to 3 lines (up to 400
characters each) as the scan returned them. Any other field, such as resume text, is refused.
It answers `{"job_id", "bullets": [...]}` with each bullet `reworded`, `relevant` or `kept`,
after the same checks as before (see [How bullet suggestions are checked](#how-bullet-suggestions-are-checked)).
Nothing is stored or logged but counts. One rewrite is one LLM request, or two when some
bullets fail the checks or come back unchanged; with Groq a failed request is retried once
(after its `Retry-After`) within `REWRITE_DEADLINE_SECONDS` (45). Rewrites have their own
limit per IP, `RATE_LIMIT_REWRITES_PER_MINUTE` (10).

Over 5 real rewrites with Groq (`openai/gpt-oss-120b`, December 2026), one job each and run
back to back after a scan of the same fictional resume: 3.8, 5.3, 9.5, 29.3 and 14.7 s
(median 9.5 s). The later ones waited for Groq's per-minute token limit to refill; a single
rewrite took 4-10 s. They used 8 requests and 3,176 tokens per rewrite on average (1,857
prompt, 1,319 answer, most of it hidden reasoning). 10 of the 12 bullets were reworded
and 2 marked already relevant.

Errors are JSON, `{"error": "a message for people", "code": "..."}`:

| Status | Code | When |
|---|---|---|
| 400 | `resume_required`, `bad_request` | No resume, or an unreadable form. |
| 413 | `too_large` | A file over 5 MB, or a job description over the limit. |
| 415 | `unsupported_type`, `bad_request` | Not a PDF, DOCX or .txt file, or not a multipart form. |
| 422 | `scanned_pdf`, `password_protected`, `empty`, `no_text`, `unreadable` | The file has no readable text. |
| 429 | `rate_limited` | More than `RATE_LIMIT_PER_MINUTE` analyses (5 by default), or `RATE_LIMIT_REWRITES_PER_MINUTE` rewrites (10), from one client in a minute. `Retry-After` says when to try again. |
| 429 | `daily_cap` | Rewrite only: the server's `REWRITES_PER_DAY` (40, all clients together) is used up. The message says scanning still works and when tailoring is back (00:00 UTC); `Retry-After` gives the seconds. The panel shows no Retry button. |
| 503 | `no_jobs`, `index_unavailable` | No job index to compare against. |
| 503 | `llm_busy`, `llm_unavailable` | Rewrite only: the LLM is at its rate limit, or could not be used. Only the bullet panel shows it, with a Retry button. |
| 504 | `timeout` | The scan passed `ANALYZE_DEADLINE_SECONDS` (30; 90 in `render.yaml`). |
| 500 | `internal` | Anything else. |

The rate limits and the daily cap are kept per process, in memory (a restart resets
them). Rate limits are keyed by the client's IP address. Behind a host's proxy every
request comes from the proxy, so say how to find the client:

- `TRUSTED_PROXY_HOPS=N`: N proxies in front of the app each append to `X-Forwarded-For`,
  so the client is the Nth entry from the right. Anything a client writes into the header
  itself lands further left and is ignored, so it cannot pick another address. A chain
  shorter than N, or an entry that is not an IP address, falls back to the TCP peer.
  The default, 0, never reads the header.
- `CLIENT_IP_HEADER=Fly-Client-IP` (for example): a header the host sets and overwrites
  on every request. Use it only on such a host; it wins over `TRUSTED_PROXY_HOPS`.

Set N to what the host really has (1 for a single load balancer). Too high, and a
client's forged entry would be believed. The Docker image runs uvicorn with
`--no-proxy-headers`, so these settings are the only place forwarded headers are read.
Browser pages from other origins may call the API only if listed in `CORS_ORIGINS`.

`GET /api/jobs` lists every indexed job for browsing: `{"count": 46, "jobs": [{"job_id",
"title", "company", "location", "required_skills"}]}`. It returns no job descriptions
and nothing from any resume; a job index that cannot be opened answers 503
`index_unavailable`.

`GET /api/provider` names the LLM provider that "Tailor my bullets" sends bullets to, for
the page's privacy notices: `{"provider": "groq", "name": "Groq", "model": "openai/gpt-oss-120b",
"sends_resume": true}`, or `"name": null, "sends_resume": false` for the mock. It never
returns a key.

### How scoring works

Retrieval only picks the 10 jobs to analyse; it is never shown as a score. It fuses
two rankings with reciprocal rank fusion: embedding similarity and the overlap of
taxonomy skills (see [Evaluation](#evaluation)). Phrases such as "no experience
with React" are ignored throughout.

The score is the weighted share of a job's required skills that the resume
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

## Groq's limits

Groq's base limits for `openai/gpt-oss-120b` are small: in December 2026 this project's
key reported 8,000 tokens a minute and 100 requests a day (`x-ratelimit-*` headers). So:

- Scans never ask Groq, so they never wait for it. Only "Tailor my bullets" does, at
  about 3,200 tokens a rewrite: two or three rewrites a minute fit the limit.
- Requests are paced by those headers: a request that would not fit the tokens left
  this minute waits until it refills, within the rewrite's own time limit.
- A 429 is retried once after the `Retry-After` Groq sends; if Groq is still
  rate-limited, the bullet panel says so and offers Retry. Scripts such as
  `seed_jobs.py` retry up to 4 times. A wait over 60 seconds (the daily limit) is not
  waited out.
- Most answer tokens are the model's hidden reasoning. `GROQ_REASONING_EFFORT=low`
  spends fewer, but it was measured and not kept (below).
- `REWRITES_PER_DAY` (40) caps the server's rewrites per UTC day, all clients together,
  below Groq's 100 requests a day: a rewrite is 1-2 requests (up to 4 with retries).
  A request that was sent counts even if it failed; one never sent does not.

**Reasoning effort, measured.** Five jobs of the fictional `ml_student.txt`, each tailored
once at `medium` and once at `low`, alternating, 50 seconds apart so that no run waited for
the token limit (December 2026):

| Effort | Time per rewrite (median, mean) | Requests | Tokens per rewrite | Rewrites passing the checks | Bullets reworded |
|---|---|---|---|---|---|
| `medium` | 4.3 s, 3.9 s | 8 | 3,013 (1,695 prompt, 1,319 answer) | 14 of 15 (93%) | 10 of 12 |
| `low` | 3.2 s, 3.0 s | 9 | 2,412 (1,829 prompt, 583 answer) | 14 of 17 (82%) | 9 of 12 |

`low` was 0.9 s faster and used 20% fewer tokens, but more of its rewrites failed the
checks (it added words such as "project" and "manage", and turned "to improve" into
"Improved"), so it needed more second asks and reworded one bullet fewer. The rule set
beforehand was to keep `low` only if the pass rate held. It did not, so rewrites stay on
`medium`. Five jobs is a small sample: the difference is 3 rejected rewrites against 1.
- A higher Groq plan raises the limits; set `GROQ_TPM` to its tokens per minute.

Before this change a scan asked Groq for the resume's skills and every job's rewrites:
13.5 seconds, 3 requests and about 10,400 tokens a scan (December 2026, the fictional
`eval/resumes/ml_student.txt`).

Switching providers does not touch the job index: the jobs' stored skills are kept and
used as they are. Only running `seed_jobs.py` again would ask the new provider.

## Deployment

Live at https://skillscan-os1h.onrender.com, on Render's free plan, from `render.yaml`
(see [Render](#render)).

### Memory

Measured on the developer's Windows 11 laptop, not on the live server (Python 3.13, one uvicorn process), reading the server
process's working set every 20 ms. "Before" is sentence-transformers on torch 2.15 (CPU);
"after" is ONNX Runtime 1.32. The two versions were run alternately, three times each for
the normal scans and twice for the largest ones, to share the machine's ups and downs:

| Moment | Before (torch) | After (ONNX Runtime) |
|---|---|---|
| Startup to ready (index opened, model loaded) | 17-42 s | 4-11 s |
| Memory after startup | 555 MB | 227 MB (256 MB at its peak while loading) |
| Peak over 7 scans of the fictional resume (5 plain, 2 with a pasted job) | 586-589 MB | **244-245 MB** |
| Peak over 7 of the largest scans (a 40,000-character resume, cut to the 30,000 read, and a 16,000-character job) | 673-675 MB | **299 MB** |
| Scan time, median of 7 (fictional resume) | 0.21 s | 0.15-0.17 s |
| Scan time, median of 7 (largest) | 3.7-3.8 s | 3.3 s |

The laptop (on battery, Balanced power plan) slowed down for minutes at a time during these
runs, and then both versions took several times longer. The startup times include every
run. The scan times leave out the runs made in those spells: one per version of the
normal scans (0.8 s before, 1.7 s after), and one ONNX run of the largest (median 5.7 s,
with one scan of 25 s).

The embeddings are the same as before. Texts embedded both ways: the 86 that building the
index and running the eval embed, plus the 46 jobs, the 12 eval resumes and 10 edge cases
(empty, accented and Chinese text, 3,000 characters with no spaces, 600 words, cut at 256
tokens). The token
ids matched exactly, the lowest cosine similarity was 0.99999988 and the largest difference
in any component 2.0e-7. Rebuilt with the ONNX model, the index gives the eval identical
results to `eval/results/taxonomy_jobs.json`, for every metric of every resume, with all
cores or with one thread.

ONNX Runtime keeps a memory pool as large as its largest batch, so `embedder.py` embeds 8
texts at a time: a batch of 32 long texts peaked near 1 GB, while 8 stays under 340 MB.
Turning the pool off saved little more and made long scans 8 times slower. Linux reports
memory a little differently and Docker is not installed here, so the image is not measured
yet. Plan on 512 MB, not less.

`EMBEDDING_THREADS` sets the threads ONNX Runtime may use (0, the default, means one per
core). On a host with a fraction of a CPU, set it to 1: a container sees all the host's
cores, not its share of them, and extra threads only wait for one another.

### Docker

```powershell
docker build -t skillscan .
docker run -p 8000:8000 -e LLM_PROVIDER=groq -e GROQ_API_KEY=<your key> skillscan
```

The `Dockerfile` has three stages. The first installs CPU-only torch (from PyTorch's CPU
index) and `requirements-export.txt`, downloads the model and runs
`backend/scripts/export_onnx.py`, which checks the ONNX model against torch. The second
installs `requirements.txt`, and fails if torch or sentence-transformers got in. The final
image takes the virtual environment from the second and only the model files from the
first, so it has no torch. It then builds the job index from the skills saved in
`backend/data/indexed_skills.json` (`seed_jobs.py --skills-from`: no LLM and no key), so
the container starts with everything local and never reaches the network for the model.
`.env` is never copied: `.dockerignore` leaves it out, and the build fails if one is
present. Keys come from the host's environment at run time. It runs as a non-root user,
listens on `PORT` (8000 by default) and has a health check on `/api/health`. **It has not
been built or run yet**: Docker is not available on this machine.

After changing `backend/data/jobs.json`, re-seed, then save the skills again with
`python backend/scripts/seed_jobs.py --export-skills backend/data/indexed_skills.json`.
A test fails until the file matches the jobs.

### Hosts

Free tiers with about 512 MB, checked against each host's own pricing and docs pages on
24 December 2026 (limits change; check again before choosing). The app's own startup,
4-11 s here on 12 cores, comes on top of each host's wake-up time, and on a tenth of a
CPU it is likely to be several times longer; that is not measured.

| Host (free tier) | Memory and CPU | Card needed? | Sleeps after | First visit after sleep | Other limits | Fit |
|---|---|---|---|---|---|---|
| Render (Free web service) | 512 MB, 0.1 CPU | Not for the free service, as far as the docs say (a payment method matters only for going over the free bandwidth) | 15 minutes with no incoming traffic | About a minute (a loading page shows) | 750 instance hours a month; may be restarted at any time; files on disk are lost on spin-down | **Fits (peak ~300 MB).** No card; slow first visit |
| Koyeb (Free instance) | 512 MB, 0.1 vCPU, 2 GB disk | Yes: a card, checked with a $29 hold that is then released | 1 hour with no traffic; cannot be changed | Not given for the free instance; 1-5 s for "deep sleep" in general, plus the app's startup | One free service per organization, in Frankfurt or Washington, D.C. | **Fits.** Stays up longest, but needs a card |
| Railway (Free plan) | Up to 1 vCPU and 0.5 GB per service | No | 5-10 minutes without *outgoing* traffic | Not stated | $5 of usage a month; services stop when it runs out; no custom domain | **Fits, tightly** (299 MB peak of 512) |
| Fly.io (Free plan) | Machine size not stated for the free plan; the smallest preset is 256 MB | $1 of credit with no card, for 7 days; $5 a month once a card is added | Configurable auto-stop; with the no-card credit, every machine stops after 5 minutes of running | Not stated | Up to 3 machines; past the $5 the whole month is billed | Fits with a card, at 512 MB |
| Google Cloud Run | Set per instance (512 MiB or more) | Yes: the free tier needs a billing account | Scales to zero when idle (no minimum instances) | Not stated: the app's own startup, about 4 s here | Each month 180,000 vCPU-seconds, 360,000 GiB-seconds and 2 million requests free | Fits; needs a billing account |
| Northflank (Sandbox) | Not stated on the pricing page ("Limited") | Yes: "a valid payment method is required" | Never: always on | No sleep | 2 services, 2 jobs, 1 database; up to $20 of resources a month; not for production | Unknown memory; card needed |
| Hugging Face Spaces (CPU basic) | 16 GB, 2 vCPU | Docker Spaces now need PRO, $9 a month | After an unstated time without visits | Not stated | Disk is not kept | Not free for a Docker app |

The pick for a free demo with no card is **Render**: the measured peak (245 MB for normal
scans, about 300 MB for the largest) leaves room in 512 MB, and the cost is about a minute
on the first visit after 15 idle minutes. **Koyeb** stays awake for an hour after each visit,
which suits a demo shown in one sitting, but needs a card. On any host, set
`TRUSTED_PROXY_HOPS` or `CLIENT_IP_HEADER` (see [API](#api)) to how its proxy passes the
client address, and keep one instance, since the rate limits and the daily cap live in the
process.

### Render

`render.yaml` is a Render Blueprint: in the Render Dashboard choose New > Blueprint and this
repository. It makes one Docker web service on the free plan, health-checked on
`/api/health`, listening on Render's port 10000 (`PORT`), redeployed on each commit.

Settings, as set in `render.yaml` (Render asks for the secret one when the Blueprint is
created; change any of them later under the service's Environment):

| Variable | Value | Secret? | Why |
|---|---|---|---|
| `GROQ_API_KEY` | your Groq key | **Yes** | Only "Tailor my bullets" uses it; scans never do |
| `LLM_PROVIDER` | `groq` | No | |
| `PORT` | `10000` | No | Render's default port. The docs do not promise to set it, so it is set here |
| `EMBEDDING_THREADS` | `1` | No | A tenth of a CPU: more threads only wait for each other |
| `ANALYZE_DEADLINE_SECONDS` | `90` | No | See below |
| `TRUSTED_PROXY_HOPS` | `1` | No | See below |
| `CLIENT_IP_CHECK` | `0` | No | `1` only while checking the hop count |
| `RATE_LIMIT_PER_MINUTE`, `RATE_LIMIT_REWRITES_PER_MINUTE`, `REWRITES_PER_DAY` | `5`, `10`, `40` | No | The defaults, written out so they are easy to find |

Everything else keeps its default. With `LLM_PROVIDER=claude` or `gemini` instead, add
`ANTHROPIC_API_KEY` or `GEMINI_API_KEY` (secret) and that provider's model variables from
`.env.example`. Do not set `CHROMA_PATH`, `EMBEDDING_MODEL` or `EMBEDDING_MODEL_DIR`: the
image's index and model are built for the defaults. `CORS_ORIGINS` stays empty, because the
page and the API share one address.

**Scan time on 0.1 CPU.** One embedding thread used 0.9 CPU-seconds for the fictional
resume, and 1.6-4 for resumes of 2,500-8,000 characters. At a tenth of a CPU that is about
9 s and 15-40 s. The largest resume read (30,000 characters) used 7-15 CPU-seconds, so up
to about 2.5 minutes. `ANALYZE_DEADLINE_SECONDS=90` covers the first two and stops the
rest with "try again" (that scan's work still finishes in the background). Two scans at
once share the CPU. While a scan works, the server sends a keep-alive comment every 15
seconds, so the browser (which gives up after 60 seconds of silence) and Render's proxy keep
the connection open. These are estimates from this laptop's CPU time, not measured on Render.

*Live*, scans turned out faster than that estimate: 2.1 s for the fictional sample resume and
7.4 s for a 5,000-character one (see [API](#api)). Past 5 seconds the scan page says the free
server is slow and offers the sample data.

**Client addresses.** Rate limits are kept per client address. Render's docs do not say how
`X-Forwarded-For` is built; they say only that requests pass through Cloudflare. Each proxy
appends the address it got the request from, and the app counts `TRUSTED_PROXY_HOPS` entries
from the right. One hop is the safe start. If it is too low, the app sees a proxy's address,
and visitors share a limit. If it is too high, a visitor could write their own address and
dodge the limit. uvicorn's own proxy handling stays off (`--no-proxy-headers`), so Render's
`FORWARDED_ALLOW_IPS` setting has no effect. To check it once live:

1. Set `CLIENT_IP_CHECK=1` under Environment and let the service restart.
2. Open `https://<your-service>.onrender.com/api/client-ip`. `client_ip` must be your own
   public address, the one a "what is my IP" page shows. In `x_forwarded_for`, your address
   should be the last entry. If it is the second-to-last, set `TRUSTED_PROXY_HOPS=2`.
3. Send a forged header:
   `curl -H "X-Forwarded-For: 203.0.113.7" https://<your-service>.onrender.com/api/client-ip`.
   `203.0.113.7` should appear on the left of `x_forwarded_for`, and `client_ip` must still
   be your address. If it shows `203.0.113.7`, the hop count is too high.
4. From another network (a phone on mobile data), `client_ip` should change to that
   network's address.
5. Set `CLIENT_IP_CHECK=0` again.

If `other_headers` shows `cf-connecting-ip` equal to your address even with the forged
header, `CLIENT_IP_HEADER=CF-Connecting-IP` is an alternative. Use it only if requests can
reach the service through Cloudflare alone, which Render's docs suggest but do not promise.

## Privacy

- SkillScan processes resumes in memory. It never stores or logs resume text, and
  the job index holds job postings only. Uploads to the API are read into memory
  and never written to a temporary file. Progress events and error responses never
  contain resume text. The result does, because it returns your own resume text and
  bullets to you for the diff view.
- The analysis result, including your resume text, is returned only to you, the
  uploader, and is never stored: not on the server, and not in your browser beyond
  the open page.
- **Scanning sends nothing to an AI provider.** The resume is read, matched and scored on
  the server alone.
- **"Tailor my bullets" sends that job's selected bullets (1 to 3 lines) to the provider
  named by `LLM_PROVIDER`** (`groq`, `claude` or `gemini`), with the job's title and
  skills, and nothing else from the resume. The provider's own data terms apply. The
  rewrite API refuses any other field, and logs only counts. The answer is kept in the
  tab's memory, never stored. The page's privacy notices (Home, Scan and About) and the
  button's own note name the provider and model the server actually uses, from
  `GET /api/provider`, or say that nothing leaves the server in demo mode.
- **Do not use real resumes with Gemini's free tier.** Google's
  [terms for unpaid services](https://ai.google.dev/gemini-api/terms) allow it to use
  what you send to improve its products, and human reviewers may read it.
- The provider SDKs obey the environment variables `GOOGLE_GEMINI_BASE_URL` and
  `ANTHROPIC_BASE_URL`. If one is set, your bullets **and API key** go to that
  address instead of Google or Anthropic. Check that you recognise it, or unset it.
- With `LLM_PROVIDER=mock`, nothing leaves your machine. `seed_jobs.py` sends job
  postings only, never a resume.

## Screenshots

Taken on 24 December 2026 with the app as it is now (Groq, the fictional
`eval/resumes/ml_student.txt` and a made-up pasted job, pinned first as [ YOUR JOB ]).

Results: the summary, top gaps and your skills, then the ranked job cards:

![Desktop results: 11 jobs ranked, best 89, the top gaps CI/CD, PostgreSQL and A/B testing, the resume's skills, and the job cards with the pasted job first](docs/screenshots/desktop-results.png)

The scan: the radar's final picture after replaying the real events, with the progress log
and the pasted job description below:

![Desktop scan page: the resume loaded, a pasted job description, the progress log, and the radar marked DONE with View results and Skip buttons](docs/screenshots/desktop-progress.png)

Job Detail after "Tailor my bullets": each original bullet and its rewording for this job
(one Groq request):

![Job Detail: the resume vs job diff, then three bullets, each with its original, the reworded version, and Copy, Accept and Reject buttons](docs/screenshots/desktop-tailored.png)

On a phone (420 px wide):

<img src="docs/screenshots/mobile-results.png" width="320" alt="Phone results: the summary with jobs ranked, best and average score, skills found, the top gaps and the resume's skills">
