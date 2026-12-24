# SkillScan

See which skills your resume is missing for a set of jobs, and get your bullets reworded
without anything made up.

**Live: https://skillscan-os1h.onrender.com** (free plan: after 15 quiet minutes the first
visit takes about a minute). No resume handy? Press "Try sample data".

![SkillScan's home page: "Find the gap. Close it." beside a skill radar](docs/screenshots/home.png)

## What it does

- Ranks a resume (PDF, DOCX or .txt) against **46 sample job postings**: fictional companies,
  written for this project, not live listings. You can also paste one job description of
  your own; it is scored first.
- Scores each job 0-100 with its matched, partial and missing skills, plus a roadmap of the
  skills most jobs need.
- "Tailor my bullets" rewords a job's 1-3 most relevant resume bullets with an LLM.
- "Download PDF" saves a report made in the browser.

## How it works

1. **Read**: the text is extracted in memory and skills are found with a fixed list
   (`backend/data/skills.json`), ignoring "no experience with X".
2. **Retrieve**: a small local embedding model (all-MiniLM-L6-v2 on ONNX Runtime) and skill
   overlap each rank the jobs in a ChromaDB index; reciprocal rank fusion picks the top 10.
3. **Score**: the weighted share of a job's required skills you have (high 3, medium 2,
   low 1). A related skill, or one you are "still learning", counts half.
4. **Rewrite**, on request: `POST /api/rewrite` sends one job's bullets to the LLM (Groq's
   `openai/gpt-oss-120b` by default; Claude or Gemini work too). The answer is validated with
   pydantic; a suggestion that adds a number, new word, stronger claim or a skill not named on
   its project is rejected.

A scan makes no LLM call. Stack: Python, FastAPI, ChromaDB, ONNX Runtime; plain HTML/CSS/JS
with Chart.js and jsPDF 4.2.1 (MIT) with the DejaVu Sans font, vendored with their licences.

## Key results

- A scan takes 2–8 seconds on the live site (December 2026: 2.1 s for a one-page resume,
  7.4 s for a two-page one).
- Memory peaks at about 245 MB on the developer's laptop, 300 MB for the largest resumes
  (590 MB before torch was replaced by ONNX Runtime), so it fits a 512 MB free host.
- Ranking quality (higher is better):

### Ranking (means over 12 labeled resumes)

| Method | nDCG@5 | P@5 | R@10 | MRR |
|---|---|---|---|---|
| First run: embeddings only | 0.762 | 0.533 | 0.827 | 0.839 |
| First run: skill overlap only | 0.851 | 0.633 | 0.844 | 0.870 |
| + negation, hybrid of both | 0.843 | 0.633 | 0.894 | 0.868 |
| SkillScan now: + extended skills list, top 10 re-sorted by score | **0.916** | **0.700** | **0.902** | **0.903** |

## Limitations

- 46 sample jobs and 12 fictional resumes: the numbers are directional. The skills list was
  extended from these same jobs, so it may read other postings less well.
- Skills, negation and "still learning" come from fixed rules that miss some phrasings.
- The rewrite checks cannot catch every change of meaning from reordering: compare each
  suggestion with your original.
- Groq's free limit (100 requests a day) caps the server at 40 rewrites a day.

## Quick setup (Windows)

```powershell
python -m venv .venv; .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt; copy .env.example .env   # set GROQ_API_KEY, or LLM_PROVIDER=mock
pip install --index-url https://download.pytorch.org/whl/cpu torch==2.15.0
pip install -r requirements-export.txt; python backend/scripts/export_onnx.py   # model, once
python backend/scripts/seed_jobs.py --skills-from backend/data/indexed_skills.json
uvicorn backend.main:app --reload    # http://127.0.0.1:8000
pytest                               # mock provider: no key, no network
```

## Privacy

- Your resume is read in memory, never stored or logged; results stay in your tab.
- A scan makes no LLM call and sends nothing to an LLM provider.
- "Tailor my bullets" sends only that job's 1-3 bullets, with its title and skills, to the
  provider in `LLM_PROVIDER`. Don't use real resumes with Gemini's free tier.

## More

- [Setup and the job index](docs/setup.md): providers, seeding, your own postings
- [How it works](docs/how-it-works.md): features, API, scoring, rewrite checks, screenshots
- [Evaluation](docs/evaluation.md): every method measured
- [Deployment](docs/deployment.md): memory, Docker, hosts, Render
- [Privacy](docs/privacy.md)

## Built with Claude Code

Built with [Claude Code](https://claude.com/claude-code), directed and reviewed by the owner.
