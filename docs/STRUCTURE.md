# SVICA: structure and what matters

Who uses it: a small group planning to move to Switzerland, English speakers with German at A2 at most,
no Swiss qualifications. They want **a job they can actually get**, fast, ideally with accommodation.
The app runs on their own PC (`start.bat`, listens on 127.0.0.1 only), so the main screen is a **desktop browser**.
Phone layout still has to work (narrow windows, later maybe LAN access), but desktop at 1280-1440px is the primary target.

The one question every screen helps answer: **"Which jobs should I apply to today, and did I follow up?"**

## Shared foundation (core/static/style.css, core/templates/base.html)

- Tokens: one gutter (`--gutter`), spacing `--space-1..6`, radii by role (`--r-control/card/modal/pill`),
  type scale by role (`--fs-caption/small/body/title/section/display`), colours as semantic variables, light + dark.
- Shell: left menu on desktop, bottom tab bar (Home, Jobs, Hidden jobs) under 760px (Luka chose this 2026-12-01). Each area keeps its colour (Jobs blue, Hidden jobs amber,
  Apartments green) as `--accent` on `<body>`.
- Components (reuse, don't invent new looks):
  - `.btn` primary (solid, **one per screen**), `.btn.light` secondary, `.btn.ghost` tertiary, `.btn.danger` destructive, `.btn.small`.
  - `.badge` read-only UPPERCASE status tag. `.phrase.ok/.problem/.cap` read-only evidence tag (with ✓ ✕ ? symbol).
  - `.chip` / `.chips` tappable multi-select (wrap an `<input type=checkbox>`; selected = tint + border + check).
  - `.tabs` / `.tab` switch between views of one list.
  - `.panel` generic box, `.card` list item with coloured left edge (`--bc`).
  - `.empty` empty state: `.empty-icon` + one `<p>` + one action button.
  - `.flash` / `.flash.error` messages, `table.list` tables (scroll inside their box on phones).
- Jobs list patterns other pages may copy (CSS in section 5, "Jobs list"): `.menu-more` (⋯ menu for rare/destructive actions),
  `.scan-status` (one status line, details on demand), `.btn.on` (switched-on status button: tint + border + ✓).
- Page-specific CSS goes in section 5 of style.css, under a comment with the page name. No inline `style=""` for new work.

## Pages

| # | Page | URL | Purpose | Most important info | Least important (demote or hide) |
|---|------|-----|---------|---------------------|----------------------------------|
| 1 | Home | `/` | Start point | What is new since last visit (new Good matches, follow-ups due), last scan time, one "Scan" action | Area descriptions everyone already knows |
| 2 | Jobs list | `/jobs/?tab=good\|possible\|hidden\|saved\|applied` | Decide which ads to apply to | Title, place + language region, chance (score), the 1-2 deciding reasons, scam warning, open-ad link, Save / Applied | Source name, "confidence", every matched phrase, per-site scan status, Re-check / Clear (rare, Clear is destructive) |
| 3 | Jobs filters | `/jobs/filters` | Set where and what to search | Places (all CH or cantons, distance), job types, my skills | Raw search-word lists (power users), translation download (one-time setup) |
| 4 | Other sites (bookmark) | `/jobs/assisted` | Search sites that forbid bots, send ads in by bookmark | One-time bookmark setup, then quick links per site | Per-site legal notes |
| 5 | Import result | `/jobs/import` (POST) | Show how sent ads scored | The scored cards, link back to Jobs | |
| 6 | Hidden jobs: watch list | `/hidden-jobs/?tab=watch\|hotel\|resort\|logistics\|farm\|cleaning\|agency` | Employers to contact directly | Employer, place + region, career page link, "changed since last check" | Social-page bookkeeping, add-employer form (collapsed) |
| 7 | Hidden jobs: applications | `/hidden-jobs/?tab=applications` | Track speculative applications | Who, when sent, **follow-up due**, reply | Letter template (collapsed, used once) |
| 8 | Hidden jobs: season calendar | `/hidden-jobs/?tab=season` | When resorts hire | Which season is hiring **now** | Past seasons |
| 9 | Apartments | `/apartments/?tab=good\|possible\|hidden\|saved\|progress` | Pick a flat or room near the job | Score (fit for a newcomer), rent + rent each, place, distance to the job town, scam warning, deciding reasons, Save / Contacted / Viewing / Applied | Source, notes, every reason (in "Why") |
| 9b | Apartments: add, find, filters, jobs with a room | `/apartments/add`, `/find`, `/filters`, `/with-job` | Paste an ad, open housing sites + bookmark, set profile / budget / work towns, jobs whose ad offers a room | | |
| 9c | Apartments: saved searches | `/apartments/search/new`, `/search/<id>`, popover on `/apartments/` | Each search has its own filters and results; popover lists past searches; Re-search opens a run, bookmark sends attach, Finish marks unseen flats "No longer listed" (never deletes); Find page says which sources are Automatic (none yet) or Manual | | |

Apartments scoring lives in `modules/apartments/scoring.py` (hide rules, score from 50, tiers); facts are read from the ad text in `facts.py`.
It is computed when the page is shown, so changing Filters re-scores everything at once. No site is read automatically yet: ads come from Add flat or the Send flat to SVICA bookmark.

Pages 5 and 8 are small; they can ride along with the thread for page 2 and page 6/7.
