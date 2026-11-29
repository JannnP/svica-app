# Translation + re-test fixes (2026-11-28/29)

Files this round changed, so parallel work can avoid clashes.

## New files
- `modules/jobs/translate.py`: offline translation de/fr/it → English (Argos Translate models run with
  `ctranslate2` + `sentencepiece`, no argostranslate/stanza/torch). Models in `data/models/{de,fr,it}_en/`
  (341 MB on disk; ignored by git). SQLite cache table `translations (hash, lang, text_en)`. Helpers:
  `translate()`, `cached()`, `listing_texts()`, `chip_parts()`, `english_chip()`, `download()` /
  `download_in_background()`. CLI: `.venv\Scripts\python -m modules.jobs.translate`.
  The matcher never calls it; scan and the Jobs page do.
- `modules/jobs/glossary.json`: job words the models get wrong in short titles ("Femme de chambre" → Room attendant,
  "Polisseur" → Polisher); used by `translate.translate()` after cleaning gender markers (":in", "(m/w/d)", "H/F").
  Short texts the first model returns unchanged are retried with the other installed models.
- `tests/test_matcher_v3.py`, `tests/test_translate_clear.py`
- this file

## Changed
- `modules/jobs/matcher.py` (small): `_softened()` — "ideally / si possible / wenn möglich…" only soften what
  follows, and not past "ou/oder/or"; new `_judge()` (a clause is hard if ANY requirement in it is unsoftened);
  chip dedupe in `add()` (same words shown once, a problem replaces an OK chip of the same line); languages use
  `_softened()`; bucket: ads in French/Italian without "English is enough" → Hidden ("Ad is in French: French
  almost certainly needed"), ads in German without a stated level → Possible ("Ad is in German: level not stated";
  only added when nothing else already makes the ad Hidden); `detect_language()` falls back to letters
  (ä/ö/ü/ß → de, é/è/à/ç → fr) when an ad has no common words at all (e.g. "Rüsten, Teller bereiten").
- `modules/jobs/rules/language.json`: "si possible", "if possible", "eventuell", "evtl.", "ev.", "allenfalls" moved
  from `advantage_words` to `ideal_words` (+ "wenn möglich", "falls möglich", "möglichst", "where possible", …).
- `modules/jobs/rules/titles.json`: factory entry list no longer has bare "horlogerie"/"opérateur" (explicit
  forms like "opérateur en horlogerie", "assemblage", "emballage" instead); 34 skilled trades added
  (polisseur, installateur, sanitaire, électricien, peintre, menuisier, … Sanitär-/Elektroinstallateur, Maler,
  Schreiner, Zimmermann, Plattenleger, Spengler, Schlosser, Schweisser, Bäcker, Metzger, Coiffeur; helper forms
  like Malerhelfer, aide-peintre, aide-cuisinier, Zimmerfrau stay entry-level).
- `modules/jobs/models.py`: `init_db()` also creates the `translations` table; new `clear_results()`.
- `modules/jobs/scan.py`: `translate_bits()` — titles + quoted chip words of non-English ads are translated when
  stored (`store_listings`, `rescore_all`); never fails a scan.
- `modules/jobs/routes.py`: `_add_translations()` for the Jobs page (cache lookup only); new routes
  `POST /jobs/<id>/translate` (full ad on click), `POST /jobs/translation/download`, `GET /jobs/translation/status`,
  `POST /jobs/clear`; bookmark list-page imports marked as previews (earlier round).
- Templates: `jobs/_card.html` (English title only, chips in English, "Show ad in English", "View original ad"),
  `jobs/index.html` ("Clear results" button with confirm), `jobs/filters.html` ("English translation" section with
  download button + progress).
- `core/static/app.js` (translate toggle), `core/static/style.css` (`.translated`, `.small-link`, `.original`).
- `modules/hidden_jobs/data/employers.json`: English hint added to two ski-lift company names.
- `requirements.txt` (+ ctranslate2, sentencepiece), `start.bat` (installs new requirements on every start; tip
  about the translation download), `.gitignore` (data/models/), `README.md`.
- Tests updated: `tests/test_matcher.py` (French ad → Hidden), `tests/test_jobs_routes.py` (earlier round).

Not touched: `modules/jobs/sources/`.

RELEASED: modules/jobs/matcher.py, modules/jobs/rules/requirements.json, modules/jobs/rules/language.json, modules/jobs/rules/titles.json, modules/jobs/models.py at 2026-11-29 00:17     (all edits were already finished; 119 tests pass).
Matcher items DONE in this round (already in the files): softeners only soften what follows ("si possible", "ideally"... up to "ou/oder/or"), chip dedupe, "Horlogerie"/bare "opérateur" removed from entry titles, 34 skilled trades, French/Italian ads → Hidden, German ads without level → Possible (not added when already Hidden), detect_language letter fallback for very short ads. Matcher items LEFT: none. models.py only got the translations table (via translate.init_db) and clear_results().
RELEASED: modules/jobs/templates/jobs/_card.html, modules/jobs/templates/jobs/index.html, core/static/style.css at 2026-11-29 00:17     (translation display, "Show ad in English", "View original ad", Clear results button: all finished).
Still mine (translation only): modules/jobs/translate.py, modules/jobs/glossary.json. No work in progress; models downloaded and stored ads already translated.
