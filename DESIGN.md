# SkillScan Design: "Terminal Radar"

Dark, techy, mission-control feel.

## Palette (CSS variables)
--bg: #0a0e14
--surface: #11161f
--border: #1f2733
--text: #c9d1d9
--text-dim: #8590a0  (secondary text; was #6b7685, which is under 4.5:1 on --surface)
--text-label: #9aa6b6 (11px uppercase labels)
--accent: #00ff9c   (matched / success)
--warn: #ffb454     (partial match)
--danger: #ff5370   (missing skill)
--info: #4dabf7

Every text colour passes WCAG AA (4.5:1) on both --bg and --surface.

## Typography
- Headings, numbers, labels: JetBrains Mono or IBM Plex Mono
- Body: Inter

## Style rules
- 1px borders, no heavy shadows
- Faint grid/scanline background at very low opacity
- Glow only on active or important elements
- Small uppercase letter-spaced labels like [ SKILL GAP ]
- Purposeful animation (typing log, ring fill, radar sweep); under
  prefers-reduced-motion every animation is off and the final state shows at once
- Keyboard: every control is a real button or link, focus is always visible,
  and after a page change focus moves to the page's heading

## Wording
- The jobs are 46 sample postings for fictional companies, written for this
  project. Wherever the site names them (Home, Scan, Results, Jobs, About, the PDF)
  it says "sample job postings" or "sample jobs", never "real jobs".
- A scan makes "no LLM call": it uses a small local embedding model. Never say a
  scan uses "no AI". Only "Tailor my bullets" calls an LLM.
- Copy is plain and specific: say what happens and with what, once per page;
  no filler ("Everything you need"), no exclamations.

## Site structure
One HTML shell (frontend/index.html) and a vanilla JS hash router. No framework,
no build step, no signup or login.

| Route | Page |
|---|---|
| `#/` | Home |
| `#/scan` | Scan |
| `#/results` | Results |
| `#/job/<job_id>` | Job Detail |
| `#/roadmap` | Roadmap |
| `#/jobs` | Jobs |
| `#/about` | About |
| anything else | 404 |

### Results store
The latest result lives in one in-memory object (js/store.js): the analysis, how
it was made (live or sample, job pasted or not) and the accept/reject choices on
bullets. It is never written to localStorage, sessionStorage, IndexedDB or
cookies, so it is gone when the tab closes or reloads. Results, Job Detail and
Roadmap read from it; with nothing in it they show "Run a scan first" with
buttons to Scan and to the sample data.

## Shell
- Navbar (sticky): the logo (frontend/assets/logo-full.svg; logo-mark.svg on
  narrow screens) linking home; links Home, Scan, Results, Roadmap, Jobs, About,
  the current one marked with aria-current="page" and an accent underline; the
  LIVE / MOCK DATA badge (LIVE green for real analyses and when no result is
  loaded, MOCK DATA amber while the sample results are loaded).
- Mobile menu (720px and narrower): a [ MENU ] toggle button (aria-expanded)
  opens the links as a full-width panel under the bar. Esc or picking a link
  closes it and returns focus to the toggle.
- Footer: a terminal-style status line ("$ skillscan · resumes processed in
  memory, never stored") and links to About and Jobs.
- 404: "[ 404 ] route not found" in the log style, the bad path shown as text,
  and buttons Home and Scan.
- A skip link ("Skip to content") is the first thing Tab reaches.

## Pages
1. Home: a large interactive radar (SVG: rings, crosshair, a rotating sweep and
   skill blips that light as the sweep passes; static with reduced motion);
   tagline "Find the gap. Close it."; buttons "Start scan" (to #/scan) and a
   prominent "Try sample data" (loads the mock results, then opens Results);
   a "Try it" strip (switch skills on and off, watch sample jobs rescore); how
   it works in 3 steps (Upload, Match, Close the gap); feature cards (Ranked
   matches, Skill radar, Resume vs job diff, Bullet rewriter, Roadmap, Never
   invents); a stats row (sample jobs, skills in them, scan time); the privacy
   promise. Its effects are described under Motion, Home.

   Privacy notices (Home's promise, the Scan lede, About's privacy list) never
   hardcode a provider. They always say "A scan makes no LLM call: a small embedding
   model on the server reads your resume", then name the one the
   server uses, from GET /api/provider ("'Tailor my bullets' sends only that job's
   1-3 bullets to Groq (openai/gpt-oss-120b)..."), or say that nothing leaves the
   server in demo mode. Until the answer arrives they say "...to the LLM provider
   the server uses".
2. Scan: terminal-style drop zone for the resume (required), and an optional
   "Target a specific job" box for a pasted job description. After upload,
   stream real pipeline steps as a log; errors show in the same log
   with what to do next. "Use sample data" loads the mock results. When done it
   opens Results. If a live scan is still running after 5 seconds, a short note
   under the buttons says the free server is slow, with a "Try sample data" link
   (a link-styled button): it drops that scan and loads the sample instead.
3. Results: a lede naming what was ranked ("The 10 closest of SkillScan's sample
   job postings (fictional companies, not live listings)"), a summary panel (jobs
   ranked, best score, average score, skills
   found, the top 3 gaps across jobs) and the ranked job
   cards with match rings (0-100), as a grid. A pasted job is pinned first,
   labelled [ YOUR JOB ]. A card is a link to its Job Detail. Buttons: Roadmap,
   Download PDF, New scan.
4. Job Detail: back link to Results, and at the top a "Tailor my bullets ↓" button
   (hidden when no bullets match) that scrolls to the bullet rewriter and moves
   focus to its "Tailor my bullets" button, or to the panel once tailored; it
   never starts the LLM request itself. Score ring and verdict, stats (matched,
   missing, critical gaps); skill radar (Chart.js); three skill lists: MATCHED
   (green), PARTIAL (amber, half credit with why) and MISSING (red, by
   importance, with a suggestion); the resume vs JD diff; the bullet rewriter;
   previous / next job in rank order. An unknown job id shows "This job is not
   in your results" with a link back.
5. Roadmap: every missing skill across all matched jobs, ranked by how many jobs
   need it, then by the sum of its importance weights (high 3, medium 2, low 1).
   Each row: rank, skill, a bar of jobs needing it, highest importance, the
   first suggestion, and the job titles as links to their Job Detail.
6. Jobs ("Browse the sample jobs"): every indexed job from GET /api/jobs (no
   resume data in that call); the lede says they are sample postings for
   fictional companies, not live listings.
   Search (title, company, skill; "/" focuses it), filters for location and
   skill, and sort (title, company, most skills). With a result in memory, jobs
   that were analysed show their score and link to their Job Detail. Loading
   shows skeleton cards; an error says what to do.
7. About: what the jobs are (samples), how scoring works (the weights, half
   credit, a worked example), the never-invent rule and the checks behind it,
   privacy, and the evaluation results (the README's 4-row table). Its LIMITS note
   links "The project's evaluation notes" to docs/evaluation.md on GitHub, every
   method measured, in a new tab (rel noopener noreferrer, and screen readers
   hear "opens in a new tab").

## Components (unchanged from the single-page UI)
- Match ring: SVG circle, filled to the score; >= 70 green, >= 45 amber, else red.
- Diff view: resume vs JD split pane, matched phrases green, partial amber,
  missing requirements underlined red; hovering or focusing a phrase lights its
  pair on the other side.
- Bullet rewriter: a scan makes no LLM call, so the panel first lists the job's 1-3
  relevant bullets labelled AS WRITTEN, a "Tailor my bullets" button and a note
  ("Sends only these 3 lines to Groq, nothing else from your resume"). In demo
  mode (no LLM provider) and for the sample data on any server, the bullets show
  as written first, and the button then reveals saved EXAMPLE OUTPUT (blue tag,
  read and copy only) from data/example_rewrites.json, with a note that starts
  "Example output:" and says where it came from and that nothing is sent: for
  the sample data, rewrites written for its fictional resume; on a demo server,
  real rewrites of a fictional resume's bullets from one run. Every example
  passed the same checks and does more than reorder words; a line that could
  only be reordered shows as ALREADY RELEVANT. "Show my bullets as written" goes
  back. It makes no API call. A job with no saved example says so. Pressing it sends only
  those bullets (POST /api/rewrite) and shows a status line; the answer is kept
  in memory per job, so coming back never asks again. Then: original (dim) vs
  suggested (bright), copy button, accept/reject, label [ REWORDED ] from your
  resume. A bullet left as it is shows once, labelled [ ALREADY RELEVANT ] or
  [ KEPT AS WRITTEN ]. If the LLM is busy, rate-limited or unreachable, only
  this panel shows the message in red with a Retry button; the rest of the page
  is untouched. When the server's daily cap is used up, the message says when
  tailoring is back, with no Retry button.

## Download report (PDF)
A "Download PDF" button on Results, Job Detail and Roadmap builds an A4 PDF in the
browser and downloads it at once as SkillScan_Report_YYYY-MM-DD.pdf (local date):
no print dialog, nothing sent to the server, nothing kept in browser storage. The
PDF library (vendor/jspdf.umd.min.js, MIT) and its font (vendor/fonts/, DejaVu
Sans cut to Latin, Greek, Cyrillic and common symbols) load only on the first
click, so pages stay light. While it builds the button says "Preparing PDF..."
(disabled, aria-busy); if it fails, a red message under it says so, with a Retry
button.

Print design: white page, dark text, real selectable text (never an image). The
logo mark is drawn in vector at the top left with "SkillScan report"; accents are
small and green (section rules, the score of a strong match; amber and red for
weaker scores). Every page has a footer: the site link, the date, "Page n of N" and
"Scores are guidance, not hiring decisions." The sample data's PDF says SAMPLE
REPORT in the header of every page and in the title.

Contents, in order:
1. Summary: a line saying the jobs are SkillScan's sample job postings (fictional
   companies), best match (job, company, score), jobs analysed, the top skill gaps
   (as Roadmap ranks them) and the skills found, with skills still being learned.
2. Top jobs: your pasted job (if any) and the 5 best ranked jobs. Each shows its
   score and verdict, matched, partial (with why) and missing skills (with
   importance), and a suggestion for each high-importance gap.
3. Tailored bullets: only jobs whose bullets were tailored in this tab, each
   original with its suggestion (and your accept/reject choice); otherwise one
   line says none were tailored.
4. Roadmap: the 10 missing skills most jobs need, with how many jobs, the
   highest importance and a suggestion.
The full resume text is never included. Long text wraps. A job's block never
splits across pages when it fits on one; a heading is never left alone at the
foot of a page.

## Motion

### Rules
- Purposeful and quiet: motion says "scanning", "found", "this one" and never
  decorates for its own sake. The existing signature animations stay as they are.
- Animate transform and opacity. Exceptions, kept small: the ring and check-mark
  strokes (stroke-dashoffset), text that decodes or counts, and colour or border
  changes on highlight. Nothing changes size or position in the layout, so there
  is no layout shift, and nothing takes over the scroll: no snapping, no scroll
  jacking, no animation that must finish before you can scroll on.
- Timing: hover and focus 150-250ms; appear on scroll 400-600ms; easing --ease.
- Under prefers-reduced-motion everything here is off: content shows in its final
  state at once (labels as text, numbers at their values, bars full, the steps
  line drawn and every step lit), and nothing slides, sweeps, shifts or counts.
  Highlights that carry information (the skill-to-job and skill-to-chart links)
  still work, without transitions.
- Never hidden: content that waits for its entrance is hidden only by a class
  that the script adds (html.motion-on) once it is running, so with no script,
  a script error or no IntersectionObserver everything simply shows. Hidden
  content stays in the accessibility tree (opacity, not display or visibility),
  and focusing something that has not appeared yet makes it appear at once.
- Never animated: form fields, error messages and the live log (Scan's form and
  log, the tailoring panel's errors, notices). Their entrances stay as they are.
- Hover effects are for a mouse or pen only (@media (hover: hover) and
  (pointer: fine)); keyboard focus (:focus-visible) gets the same highlight.
  Touch gets neither.

### Appear on scroll (js/motion.js)
One IntersectionObserver; each element plays once, when its top passes about an
eighth of the screen above the bottom edge, then is no longer watched.
- Sections (data-reveal) fade in and rise 20px over 500ms. Cards in a group
  (children of data-reveal-group) follow each other 70ms apart, counted among
  those appearing together, so a card scrolled to later never waits for the
  cards above it. Marked: Home's How it works, Features and Privacy; About's
  sections; Job Detail's radar, lists, diff and bullet panels; Roadmap's rows;
  the Jobs list on its first draw (not when a filter redraws it). Results keeps
  its own entrance (cards in rank order with their rings) unchanged.
- [ LABELS ] decode: the bracketed word of a section label scrambles through
  random characters and settles left to right, under 400ms, when it comes into
  view. It is monospace and keeps its length, so nothing moves. Screen readers
  get only the final word: the scrambling runs in an aria-hidden copy next to a
  visually hidden final text. Labels inside cards (job, feature and roadmap
  cards), bullets and buttons do not decode.
- How it works (Home): a thin rail joins the three steps, with a node at each.
  As you scroll through the section the rail draws from the first step toward
  the last (scaleX in a row, scaleY in one column), and each step lights up
  (accent border, its number glows) when the rail reaches it. Scroll position
  drives it, read in a passive listener and drawn once per frame, only while the
  section is near the screen; it only ever grows, so it plays once.
- Roadmap: when a row appears, its demand bar fills from the left (scaleX,
  600ms) and its numbers count up from 0 (jobs needing it, weight). Counted
  numbers keep the width of their final value, so the text after them stays put.
- About: the evaluation table's numbers count up from 0.000 when the table
  appears (600ms). Counting runs in an aria-hidden copy; screen readers read the
  final value.

### Hover and focus
- Buttons (.btn): a light band sweeps across once (250ms) on hover or keyboard
  focus, and they press in slightly while held (scale 0.97). Disabled buttons do
  neither.
- Feature cards (Home): see Motion, Home.
- Nav links: an underline draws in from the left (scaleX) on hover or focus;
  the current page keeps its full underline.
- Skill chips on Results (Top gaps and Your skills): hovering or focusing a chip
  highlights the job cards that need that skill (matched, partial or missing)
  and dims the rest to 35%; a status line says "Docker: 3 of 8 jobs need it". The chips
  are buttons: click or Enter pins the highlight (aria-pressed), again or Esc
  clears it.
- Skill radar (Job Detail): hovering or focusing a skill in the Matched, Partial
  or Missing list highlights its point on the chart (Chart.js active point and
  tooltip), and hovering a point on the chart highlights its skill in the list.
  The list items are focusable for this.

### Home (js/hero.js, js/tryit.js, js/pages/home.js)
One main effect per section, so the page feels polished and not noisy. Every
hover effect also runs on keyboard focus and, on touch screens, on a tap. The
headline and "Start scan" are ready at once: Home has no fade-in, and the boot
intro over it lasts about 1.5s and any key, click or tap ends it (see Signature
animations). Hero effects run in one
requestAnimationFrame loop that stops while the hero is off screen or the tab
is hidden, and never starts under reduced motion.

- Hero radar (the main effect): the sweep turns on its own; with the pointer
  over the radar it eases round to point at it, and turns on again when the
  pointer leaves. Blips light as the sweep passes and fade over about 2.5s;
  blips within reach of the pointer brighten and show their skill name
  (PYTHON, DOCKER, SQL...). A click (or tap) sends a ping ring out from that
  point, and every blip the ring passes lights with its name. By keyboard the
  radar is one tab stop: arrow keys step from blip to blip (the sweep follows,
  the name shows, a visually hidden status line reads it out), Enter or Space
  pings from the selected blip, Esc clears. Screen readers get a label listing
  the found and missing skills.
- Spotlight: a soft green glow follows the pointer across the hero and shows
  the grid inside it (two gradients on the hero's background, centred by CSS
  variables and repainted only when the glow moves; a separate layer moved by
  transform stalled scrolling in testing). With no pointer it rests on the radar.
- "Start scan": with the pointer near it, it pulls toward the pointer, 6px at
  most, and four corner brackets close in on it and lock like a target. Keyboard
  focus locks the brackets without the pull.
- Logo (every page, js/shell.js): hovering, focusing or tapping the logo runs
  one fast radar sweep over its mark (0.6s).
- Try it strip, under the hero: 8 skill chips (toggle buttons, aria-pressed) and
  3 sample jobs from mock_data.json, labelled "Sample jobs". Each toggle rescores
  the jobs at once in the browser with the app's own formula and weights (high
  3, medium 2, low 1; score = weighted share of required skills held). The
  browser leaves out half credit for related skills, which none of these chips
  earns for these jobs: a test compares every combination with
  analyzer.score_skills. A score ring
  shows the best of the three; each job card lists its required skills, lit
  when held, so cards never change size. A visually hidden status line reads
  the best match. It ends with a "Scan your real resume" button.
- How it works: hovering, focusing or tapping a step plays its small preview
  once: a file drops into the tray (Upload), the radar finds three blips
  (Match), a gap in a bar closes (Close the gap). The scroll-drawn rail stays.
- Feature cards: a slight 3D tilt toward the pointer (3 degrees at most) and a
  glow that follows the pointer along the border; the icons still act out their
  meaning (RANKED's ring fills, RADAR's sweep turns, DIFF's lines light, BULLETS'
  line rewrites, ROADMAP's bars rise, HONEST's check draws). The corner brackets
  stay still. Cards take keyboard focus (the border lights, no tilt); a tap
  lights the border where it landed. The Bullet rewriter card holds a
  before/after slider (a native range input: drag, arrow keys or tap) over a
  fictional bullet whose rewrite only rephrases it: no new skill, tool or number
  (a test runs it through the app's own rewrite check). Words swap whole as the
  handle moves, never cut mid-word: left of the handle the original's words
  that end before it, right of it the rewrite's words that start after it.
- Stats row: "Sample jobs" and "Skills these jobs ask for" (distinct skills), both read
  from GET /api/jobs when the page opens (a dash if the index is unavailable),
  and the scan time measured on the live site, as the README states it. Each stat is a button: hover,
  focus or tap shows a short explanation (also its accessible description);
  Esc closes it. Space for the numbers is reserved, so nothing shifts as they
  arrive.
- Reduced motion: the radar and logo sweep stand still, the spotlight rests on
  the radar, nothing pulls, tilts or plays; previews show their end frame. What
  carries information still works without movement: blip names near the
  pointer or keyboard selection, the Try it scores, the slider and the stats.

### Signature animations
All of them are off under prefers-reduced-motion: the final state shows at once
and nothing moves. None of them blocks input.

- Boot intro (js/boot.js): on page load, an overlay types three short terminal
  lines, then the logo mark assembles (corners slide in, rings grow, the sweep
  turns in, blips pop) and SKILLSCAN appears letter by letter; then it fades.
  About 1.5s in all: the lines type while the logo starts to assemble, so it
  stays short on every page, Home included. Once per page load (not on route
  changes). Any key, click or tap skips it, and a "[ press any key to skip ]" hint says so. The page is
  already rendered underneath; the overlay is aria-hidden. The lines claim
  nothing that is not true ("mode: in memory · nothing stored").
- Live scan radar (js/scanradar.js), beside the log on Scan (above the log in
  one column, shown once a scan starts). It moves only on real events from the
  server's stream (step events carry a `stage` and a `count`):
  | Event | Radar |
  |---|---|
  | scan starts | sweep turns, status [ SCANNING ] |
  | `parse` | the centre pulses: resume read |
  | `skills`, count N | N green blips appear near the centre |
  | `pasted`, count N | one blue dot: your job |
  | `jobs`, count N | N dim dots appear in the outer band |
  | `analyze` | status line only (which jobs is not known yet) |
  | result | skill blips take your skills' names; skills a ranked job matched brighten, the others dim; ranked jobs become bright dots, nearer the centre the higher the score; the top gaps (as on Roadmap) pulse red with their names; status [ DONE ] |
  | error | sweep stops, status [ STOPPED ] in red |
  The sweep only says "running"; there is no progress bar or percentage. The
  sample data has no stream, so it goes straight to the result picture. A scan
  takes 2-8 seconds on the live site (under one on a laptop), so the radar replays the real events in order, 250ms
  apart, then holds 0.5s on the result: never more than 2s after the result
  arrived. A "Skip ›" button under the radar, or Esc, opens Results at once.
  With reduced motion there is no replay: Results opens when the result is in.
- Score reveal: each ring fills while its number counts up from 0 in step
  with it; on Results the cards appear in rank order and each ring starts when
  its card appears. Best and average scores count up too.
- Page transition: on each route change (not the first page) a thin green
  scan line sweeps down the screen while the new page fades in (about 0.4s).
  Home does not fade in, so its headline is there at once.
- Job cards on Results tilt slightly toward the pointer (at most 4 degrees)
  with a soft glow under it; only with a mouse or pen (hover-capable pointer).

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

## GET /api/jobs
{"count": 46, "jobs": [{"job_id", "title", "company", "location",
"required_skills": [{"skill", "importance"}]}]}: no descriptions, nothing from
any resume.
