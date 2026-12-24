# Evaluation

Back to the [README](../README.md).


`eval/` measures how well retrieval ranks the 46 sample jobs against 12 labeled resumes.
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

## Results (means over 12 resumes)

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

## Limitations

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
