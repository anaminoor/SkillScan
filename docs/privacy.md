# Privacy

Back to the [README](../README.md).


- SkillScan processes resumes in memory. It never stores or logs resume text, and
  the job index holds job postings only. Uploads to the API are read into memory
  and never written to a temporary file. Progress events and error responses never
  contain resume text. The result does, because it returns your own resume text and
  bullets to you for the diff view.
- The analysis result, including your resume text, is returned only to you, the
  uploader, and is never stored: not on the server, and not in your browser beyond
  the open page.
- **A scan makes no LLM call.** The resume is read, matched and scored on the server,
  with a small local embedding model (all-MiniLM-L6-v2); nothing goes to an LLM provider.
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
