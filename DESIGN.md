# SkillScan Design: "Terminal Radar"

Dark, techy, mission-control feel: a radar console that finds the gap between a
resume and the jobs it is aimed at. Rich, but never noisy: one accent colour,
thin lines, glow only where something is active or important.

## Palette (CSS variables, `frontend/css/tokens.css`)
--bg: #0a0e14
--surface: #11161f
--border: #1f2733
--text: #c9d1d9        (body text: 11.8:1 on surface)
--text-label: #9aa6b6  (small uppercase labels: 7.3:1)
--text-dim: #8590a0    (secondary text: 5.6:1 on surface, 4.7:1 on tinted chips)
--accent: #00ff9c      (matched / success / active)
--warn: #ffb454        (partial match, notices, sample data)
--danger: #ff5370      (missing skill, errors)
--info: #4dabf7        (your pasted job, low-importance gaps, focus ring)

Every text colour passes WCAG AA (4.5:1) on --bg, --surface and the 8% tints.
Disabled controls are the only exception, as WCAG allows.

## Typography
- Headings, numbers, labels, terminal text: JetBrains Mono (IBM Plex Mono, ui-monospace)
- Body: Inter
- Labels: 11px uppercase, letter-spaced 0.14em, in brackets: `[ SKILL GAP ]`
- Section headers carry a number: `[ 02 / HOW IT WORKS ]`

## Style rules
- 1px borders, no heavy shadows; 4px radius
- Faint grid and scanline background at very low opacity
- HUD corner brackets (like the logo's viewfinder) on key panels only: the hero
  radar, the scan console, the best-match summary, a job's score panel
- Glow only on active or important elements
- Purposeful motion: radar sweep, ring fill, page fade/slide, typing log
- `prefers-reduced-motion`: the radar stands still with its blips shown, rings
  are drawn filled, pages swap without transitions, nothing scrolls smoothly
- Visible focus: 2px --info outline on every focusable element

## Brand
- `frontend/assets/logo-full.svg` (mark + wordmark) in the navbar
- `frontend/assets/logo-mark.svg` large in the home hero
- `frontend/assets/favicon.svg` as the favicon
- Used as files (`<img>`), never redrawn or inlined (their ids would clash)

## Shell (one page, `frontend/index.html`)
- **Navbar** (sticky): logo (links home), page links (Home, Scan, Results,
  Roadmap, Jobs, About; the current one marked `aria-current="page"` with an
  accent underline), the LIVE / MOCK DATA badge, and a "New scan" button.
  Under 860px the links fold into a hamburger menu (Esc or a link closes it).
- **View**: the current page, fading/sliding in on each route change. Focus moves
  to the page heading; the document title follows the page.
- **Footer status bar**, styled as a terminal line:
  `● backend online · 46 jobs indexed · llm gemini (gemini-3.8-flash / gemini-3.5-flash-lite) · v0.9.0`
  from `GET /api/status`; a skeleton while loading, "backend offline" in red on failure.
- **Keyboard**: `/` focuses the search on Jobs, `n` starts a new scan, `Esc` closes
  menus. Ignored while typing in a field or with a modifier key.

## Routes (hash router, no framework, no build step)
| Route | Page |
|---|---|
| `#/` | Home |
| `#/scan` | Scan: upload, optional target job, live terminal log |
| `#/results` | Results: summary and ranked job cards |
| `#/job/:id` | Job detail |
| `#/roadmap` | Skill roadmap across all analysed jobs |
| `#/jobs` | Browse the indexed jobs |
| `#/about` | How it works, rules, privacy, stack |
| anything else | 404: "No signal" with a way home |

## State and privacy
- The analysis result lives in one in-memory store shared by the pages, with how
  it was made (live or sample data, whether a job was pasted).
- Never written to localStorage, sessionStorage, cookies or the URL. A reload
  forgets it.
- Results, Job detail and Roadmap with no result show an empty state:
  "Run a scan first", a button to `#/scan` and one for the sample data.
- A scan keeps running if you leave the Scan page; its log is still there when
  you come back, and a small toast offers the results when it finishes.

## Pages
1. **Home**: hero with the logo mark, the tagline "Find the gap. Close it.",
   buttons "Start scan" and "Try sample data", and a large radar: CSS rings and
   crosshair, a rotating sweep, blips lighting up as it passes (green = skill
   found, red = gap). Then `[ 01 / HOW IT WORKS ]` (upload, scan, close the gap),
   `[ 02 / FEATURES ]` (match score, skill radar, resume vs JD diff, honest
   bullet rewrites) and `[ 03 / PRIVACY ]` ("processed in memory, never stored").
2. **Scan**: drop zone for the resume (required), "+ Target a specific job"
   (optional pasted job description, 50,000 characters), "Run scan" and "Use
   sample data", and the live terminal log of the server's steps and notices with
   a moving clock. Errors land in the log with what to do next. When the result
   arrives: go to Results.
3. **Results**: notices banner; summary (best match with ring, average score,
   jobs ranked, top gaps across jobs); ranked job cards (ring, rank or
   [ YOUR JOB ], matched/partial/missing counts) linking to `#/job/:id`. Under
   720px the summary comes first and the list shows its top 3 until "Show all".
4. **Job detail**: breadcrumb back to Results, prev/next job; score panel (big
   ring, title, company, verdict, matched/missing/critical counts); skill radar
   (Chart.js); skills in three groups (matched, partial with its reason, missing
   with importance and suggestion); resume vs JD diff; bullet rewriter. Under
   720px: score panel, radar, skills, then the rest.
5. **Roadmap**: missing skills across all analysed jobs, ranked by the sum of
   their importance weights (high 3, medium 2, low 1), then by how many jobs ask.
   Each card: skill, highest importance, "needed by 5 of 10 jobs" with a bar for
   that share and the total weight, the jobs (links), the suggestion; a filter by
   importance. Above: a "skills you already have" strip with how many jobs each
   one counts for. Computed in the browser from the result.
6. **Jobs**: every indexed job from `GET /api/jobs`, with a search box (title,
   company, skill), a role filter (role families read off the title), a skill
   filter (or click a skill chip) and a sort. With a result in memory,
   each analysed job shows its score and links to its detail page. Skeleton
   cards while loading.
7. **About**: how scoring works, the never-invent rule for bullets, privacy, the
   tech stack, and an evaluation placeholder.

## Components
- **HUD panel** (`.panel.hud`): surface panel with four accent corner brackets.
- **Section header** (`.section-head`): `[ 02 / FEATURES ]` label plus an h2.
- **Match ring**: 0-100, green 70+, amber 45-69, red below; animated fill.
- **Job card**: ring, rank, title, company, counts; hover lifts the border to
  --text-dim; the current one glows.
- **Chips**: lit (on the job's requirements), amber (related or still learning:
  counts half), dim (not asked for).
- **Diff view**: resume vs JD split pane, matched phrases green on both sides,
  partial amber, missing requirements underlined red on the JD side.
- **Bullet rewriter**: original (dim) vs suggested (bright), copy, accept/reject,
  labelled [ REWORDED ], [ ALREADY RELEVANT ] or [ KEPT AS WRITTEN ].
- **Badge**: LIVE (green dot) for real analyses, MOCK DATA (amber) for the sample.
- **Notices banner**: small amber rows, one per notice.
- **Skeleton**: surface blocks with a slow shimmer (static with reduced motion).
- **Empty state**: label, one sentence, primary and secondary button.
- **Toast**: bottom-right, one line and a link; polite live region.

## Responsive
- Desktop (1100px+): multi-column pages, nav links inline.
- 768px: two columns where it helps; below 860px the nav links fold into the hamburger.
- 420px: one column, hamburger menu, the selected job's overview before lists,
  no sideways scrolling anywhere.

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
