# Job Hunt Module Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** A local, modular app on the user's Windows PC that scans Swiss job sources and sorts ads into Good match / Possible / Hidden for an English-speaking, no-experience job seeker, plus a Hidden jobs area (watchmaking + hotels).

**Architecture:** Flask app in the browser. `core/` owns the menu, colours, settings, SQLite and module discovery. Each feature is a package in `modules/` exposing a `MODULE` object; the core builds the menu from those. Job sites are one file each under `modules/jobs/sources/`, all returning a common `Listing`. Matching rules are JSON files under `modules/jobs/rules/`.

**Tech Stack:** Python 3.11+, Flask, requests, beautifulsoup4, sqlite3 (stdlib), pytest. Vanilla JS/CSS, no build step.

**Spec:** Claude Doc "Swiss job hunt app: design" (https://claude.ai/artifact/Tb4NTESeaLGjgBEAbaTNHw)

## Global Constraints

- Runs locally on Windows; started by double-clicking `start.bat`; binds to 127.0.0.1 only.
- No automatic reading of sites whose terms forbid it: jobs.ch, jobup.ch, hotelcareer.ch (StepStone terms 4.3.4), Indeed, LinkedIn, Facebook, Instagram. These are `mode="assisted"`.
- Automatic sources: Job-Room, PROMAN, ValJob. At most one request per second per site.
- German limit: none, A1, A2 = OK; B1 or higher, or fluent/good-German phrases = Hidden.
- Hidden results are stored, never deleted; hidden from view unless "Show Hidden" is on.
- Default places: all of Switzerland. Unknown location is kept, never dropped.
- French-region employers in Hidden jobs only shown when "Include French-speaking regions" is on (default off).
- Colours: Jobs blue `#2563eb`, Hidden jobs amber `#d97706`, Apartments green `#16a34a`, Settings grey `#64748b`; badges good green, possible yellow, hidden grey; red `#dc2626` for scam/broken source.
- Speculative application follow-up reminder: 10 days.

## Review Focus

1. A source that errors or changes its page layout: scan still finishes, other sources' results appear, that source shows a red "needs fixing" badge. Test in Task 4.
2. An ad in French that never mentions English: never "Good match". Test in Task 2.
3. "Deutsch von Vorteil" or "German is a plus" must not trigger the German-required rule even though "Deutsch" appears. Test in Task 2.
4. The same job seen twice (same source + id) or re-scanned: no duplicate rows; user status (Saved/Applied/Not for me) preserved. Test in Task 3.
5. Assisted import with junk or empty payload: returns 400, nothing stored. Test in Task 5.

---

### Task 1: Core shell (registry, db, settings, web, menu)

**Files:** `app.py`, `core/registry.py`, `core/db.py`, `core/settings.py`, `core/web.py`, `core/templates/base.html`, `core/templates/home.html`, `core/static/style.css`, `start.bat`, `requirements.txt`, `tests/test_core.py`

**Interfaces – Produces:**
- `Module(id: str, name: str, colour: str, order: int, blueprint: Blueprint | None, init_db: Callable[[sqlite3.Connection], None] | None, enabled: bool = True, soon: bool = False)`
- `discover_modules() -> list[Module]` (imports every `modules.<pkg>.MODULE`, sorted by `order`)
- `get_db() -> sqlite3.Connection` (row_factory Row; path from `SVICA_DB` env or `data/svica.db`)
- `get_setting(module: str, key: str, default) -> Any`, `set_setting(module, key, value)` (JSON in `settings` table)
- `create_app(db_path: str | None = None) -> Flask`

- [ ] Test: `create_app` with tmp db; GET `/` returns 200 and contains each enabled module name; Apartments shows "soon".
- [ ] Test: `set_setting("jobs","x",[1,2])` then `get_setting` returns `[1,2]`; unknown key returns default.
- [ ] Implement, run `pytest tests/test_core.py`, commit.

### Task 2: Matcher and rules

**Files:** `modules/jobs/matcher.py`, `modules/jobs/rules/{language,experience,skills,scam}.json`, `tests/test_matcher.py`

**Interfaces – Produces:**
- `Listing` dataclass in `modules/jobs/models.py`: `source, source_id, title, company, location, canton, text, url, posted (str|None), language (str|None)`
- `MatchResult(bucket: "good"|"possible"|"hidden", confidence: "high"|"medium"|"low", reasons: list[Reason], ad_language: str, scam_flags: list[str])`; `Reason(group: str, phrase: str, effect: "ok"|"problem"|"cap")`
- `detect_language(text) -> "en"|"de"|"fr"|"it"`
- `score(listing: Listing, skills: set[str]) -> MatchResult`

Rules: German CEFR level found within 40 chars of a German-language word: A1/A2 ok, B1+ problem. Phrase lists per group in JSON. Ad in de/fr/it with no English-ok phrase → cap at possible. Experience years ≥1 or required diploma → problem unless an experience-ok phrase also present (then cap). Skill requirement phrases: ticked → ok reason, unticked → cap. Confidence: high = explicit language AND experience phrases; medium = one; low = none.

- [ ] Tests (each one ad text → expected bucket): English ad "no experience needed, English speaking team" → good/high; "Fliessend Deutsch, mehrjährige Erfahrung" → hidden; "Deutsch von Vorteil, Quereinsteiger willkommen" in German ad → possible (cap by ad language); same + "English is enough" → good; "German B1 required" → hidden; "German A2" → not hidden; French ad "sans expérience" with no English → possible; "français courant" → hidden; "2 years of experience" → hidden; "experience is a plus" → good if English; "contact us on WhatsApp, registration fee" → scam_flags non-empty; driving-licence ad with skill ticked vs not.
- [ ] Implement, run `pytest tests/test_matcher.py`, commit.

### Task 3: Listing store and regions

**Files:** `modules/jobs/models.py` (store functions), `modules/jobs/regions.py`, `modules/jobs/data/towns.json`, `tests/test_store.py`, `tests/test_regions.py`

**Interfaces – Produces:**
- `init_db(conn)`; `upsert_listing(conn, listing, result) -> int` (unique on source+source_id; keeps `status`, sets `is_new` only on first insert); `list_listings(conn, buckets: set[str], cantons: set[str]|None, near: tuple[float,float,float]|None, status: str|None) -> list[Row]`; `set_status(conn, id, status)`; `mark_seen(conn)`
- `CANTONS: dict[str, {"name","lang"}]`; `resolve_place(text) -> (town|None, canton|None, lat|None, lon|None)`; `distance_km(a, b) -> float`

- [ ] Tests: upsert twice → 1 row, status kept; `resolve_place("Biel/Bienne BE")` → canton BE; `resolve_place("Zermatt")` → VS; unknown → (None,...) and listing still returned when canton filter is "all".
- [ ] Implement, run tests, commit.

### Task 4: Sources and scan

**Files:** `modules/jobs/sources/__init__.py` (base + registry), `sources/jobroom.py`, `sources/proman.py`, `sources/valjob.py`, `sources/assisted.py` (jobs.ch, jobup.ch, hotelcareer.ch, Indeed, EURES search URL builders), `modules/jobs/scan.py`, `tests/test_scan.py`

**Interfaces – Produces:**
- `class Source: id, name, mode ("auto"|"assisted"), homepage; fetch(query: SearchQuery) -> list[Listing]` (auto); `search_urls(query) -> list[(label,url)]` (assisted)
- `SearchQuery(keywords: list[str], cantons: list[str])`
- `run_scan(conn, sources, skills) -> ScanReport(per_source: dict[id, {"count","error"}], new: int)`

- [ ] Test with a fake source that raises and one that returns 2 listings → scan completes, error recorded for one, 2 rows stored.
- [ ] Implement real sources with HTML/JSON parsing kept in small `parse_*` functions; network verified on the user's PC (sandbox cannot reach the sites).
- [ ] Commit.

### Task 5: Jobs pages and assisted import

**Files:** `modules/jobs/__init__.py`, `modules/jobs/routes.py`, `modules/jobs/templates/jobs/*.html`, `core/static/app.js`, `tests/test_jobs_routes.py`

Routes: `GET /jobs` (tabs good/possible/hidden, filters), `POST /jobs/scan`, `POST /jobs/<id>/status`, `GET|POST /jobs/filters` (cantons, near town+km, skills, show hidden), `GET /jobs/assisted` (search links + bookmarklet), `POST /jobs/import` (JSON from bookmarklet, CORS for jobs.ch/jobup.ch/hotelcareer.ch origins).

- [ ] Tests: import valid payload → 201 and row; empty/junk → 400; `/jobs` renders matched phrases.
- [ ] Implement, run tests, commit.

### Task 6: Hidden jobs area

**Files:** `modules/hidden_jobs/{__init__,store,routes,checker}.py`, `modules/hidden_jobs/data/employers.json`, templates, `tests/test_hidden_jobs.py`

- Employer: `id, name, industry ("watch"|"hotel"|"agency"), town, canton, lang_region, careers_url, social: dict, checked_note`
- Applications: `employer_id, sent_on, contact, reply, follow_up_on = sent_on + 10 days`
- `check_careers(conn)` fetches careers page, stores text hash, flags changed.
- Season calendar shown statically (summer hiring Feb–Apr, winter Aug–Oct).

- [ ] Tests: French-region employers hidden unless setting on; follow-up date = +10 days; changed hash flags employer.
- [ ] Implement, run tests, commit.

### Task 7: Install on the user's PC and live-test sources

- [ ] Copy to `E:\projectsClaude\svica-app`, run `start.bat` (creates venv, installs requirements), run `pytest`, run one scan, fix any source parser against real responses.
