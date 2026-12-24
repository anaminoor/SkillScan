# How it works

Back to the [README](../README.md).

The site is one HTML page with a hash router: Home, Scan, Results, Job Detail, Roadmap, Jobs
and About (see `DESIGN.md`). Upload a resume (and, optionally, paste one job to target) and
the page streams the server's progress, then shows the ranked results. "Try sample data"
loads `mock_data.json` and needs no API key; the header badge says LIVE or MOCK DATA.
Results stay in the open tab only, never in browser storage.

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
  "Tailor my bullets" asks the LLM to reword them for that job (`POST /api/rewrite`). Then:
  original vs suggested bullet, with copy and accept/reject. Each bullet is labelled REWORDED,
  ALREADY RELEVANT (only a word swap was possible) or KEPT AS WRITTEN. The answer is kept in
  the tab's memory, so a job is never asked twice. If the LLM is busy or rate-limited, only
  that panel says so, with a Retry button; the rest of the page keeps working.
  In demo mode (`LLM_PROVIDER=mock`) the button shows **Example output** instead: Groq
  rewrites of the fictional sample resume's bullets for the 10 jobs that best fit it, saved
  in `frontend/data/example_rewrites.json` after passing the checks. It makes no API call.

**Rule for suggestions:** suggested bullets only reword content that is already
on your resume. They never invent experience.

## Tech stack

- Python, FastAPI
- 46 sample job postings (`backend/data/jobs.json`): fictional companies, not live listings
- all-MiniLM-L6-v2 embeddings, run with ONNX Runtime (no torch at run time), and ChromaDB (vector store)
- An LLM for bullet suggestions (and, in `seed_jobs.py`, job skills): Groq (`openai/gpt-oss-120b`) by default, or the Claude or Gemini API, chosen with `LLM_PROVIDER`; a `mock` provider needs no key. Scans use the skills taxonomy instead.
- Plain HTML/CSS/JS with Chart.js and, for the PDF report, jsPDF 4.2.1 (MIT) with the
  DejaVu Sans font (cut to Latin, Greek, Cyrillic and common symbols), all vendored in
  `frontend/vendor/` with their licences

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
[Memory](deployment.md#memory)). With the LLM in the scan, as it once was, it took 13.5 s.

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

## How scoring works

Retrieval only picks the 10 jobs to analyse; it is never shown as a score. It fuses
two rankings with reciprocal rank fusion: embedding similarity and the overlap of
taxonomy skills (see [Evaluation](evaluation.md)). Phrases such as "no experience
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

## How bullet suggestions are checked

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

## Screenshots

Taken on 24 December 2026 with the app as it is now (Groq, the fictional
`eval/resumes/ml_student.txt` and a made-up pasted job, pinned first as [ YOUR JOB ]).

Results: the summary, top gaps and your skills, then the ranked job cards:

![Desktop results: 11 jobs ranked, best 89, the top gaps CI/CD, PostgreSQL and A/B testing, the resume's skills, and the job cards with the pasted job first](screenshots/desktop-results.png)

The scan: the radar's final picture after replaying the real events, with the progress log
and the pasted job description below:

![Desktop scan page: the resume loaded, a pasted job description, the progress log, and the radar marked DONE with View results and Skip buttons](screenshots/desktop-progress.png)

Job Detail after "Tailor my bullets": each original bullet and its rewording for this job
(one Groq request):

![Job Detail: the resume vs job diff, then three bullets, each with its original, the reworded version, and Copy, Accept and Reject buttons](screenshots/desktop-tailored.png)

On a phone (420 px wide):

<img src="screenshots/mobile-results.png" width="320" alt="Phone results: the summary with jobs ranked, best and average score, skills found, the top gaps and the resume's skills">
