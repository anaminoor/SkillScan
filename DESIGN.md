# SkillScan Design: "Terminal Radar"

Dark, techy, mission-control feel.

## Palette (CSS variables)
--bg: #0a0e14
--surface: #11161f
--border: #1f2733
--text: #c9d1d9
--text-dim: #6b7685
--accent: #00ff9c   (matched / success)
--warn: #ffb454     (partial match)
--danger: #ff5370   (missing skill)
--info: #4dabf7

## Typography
- Headings, numbers, labels: JetBrains Mono or IBM Plex Mono
- Body: Inter

## Style rules
- 1px borders, no heavy shadows
- Faint grid/scanline background at very low opacity
- Glow only on active or important elements
- Small uppercase letter-spaced labels like [ SKILL GAP ]
- Purposeful animation (typing log, ring fill); respect prefers-reduced-motion

## Screens
1. Upload: terminal-style drop zone for the resume (required), and an optional
   "Target a specific job" box for a pasted job description. After upload,
   stream real pipeline steps and notices as a log; errors show in the same log
   with what to do next. "Use sample data" loads the mock results.
2. Results dashboard: left = ranked job cards with match ring (0-100);
   center = skill radar chart (Chart.js); right = tabs GAPS / MATCHED / BULLETS.
   In one column (720px and narrower) the selected job's overview and radar
   come first, then the job list showing its top 3 with a "Show all" toggle;
   picking a job scrolls back up to its overview.
3. Diff view: resume vs JD split pane, matched phrases green, missing
   requirements underlined red.
4. Bullet rewriter: original (dim) vs suggested (bright), copy button,
   accept/reject, label [ REWORDED ] from your resume. A bullet left as it is
   shows once, labelled [ ALREADY RELEVANT ] or [ KEPT AS WRITTEN ].
5. Header badge: LIVE (green) for real analyses, MOCK DATA (amber) for the
   sample results. A pasted job is pinned first, labelled [ YOUR JOB ]. Notices
   about how a result was made show as a small amber banner over the results.

## Mock data format (mock_data.json)
{
  "resume_skills": ["Python", "PyTorch", "SQL", "Git"],
  "matches": [
    {
      "job_id": "j_101",
      "title": "ML Engineer Intern",
      "company": "Acme AI",
      "score": 78,
      "matched_skills": ["Python", "PyTorch", "Git"],
      "missing_skills": [
        { "skill": "Docker", "importance": "high",
          "suggestion": "Containerize one of your projects" }
      ],
      "bullets": [
        { "original": "Built an image classifier using PyTorch",
          "suggested": "Developed and trained a PyTorch image classifier ...",
          "reason": "Aligns with the job's emphasis on model training",
          "status": "reworded" }
      ]
    }
  ]
}