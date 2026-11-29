# Requirement detection + chance ranking (2026-11-29)

Files this round changed, so parallel work can avoid clashes.

## New files
- `modules/jobs/likelihood.py` + `modules/jobs/rules/likelihood.json`: chance score 0-100 and tiers
  (good / likely / maybe / long_shot; below 30 the matcher moves the ad to Hidden as "Very unlikely").
- `tests/realset/`: 842 real ads (`raw/*.json` Job-Room detail JSON, `agency_ads.jsonl` PROMAN), `labels.json`,
  `load.py`, `evaluate.py`, `review.py`, `make_labels.py`, `fetch_realset.py`, `fetch_agency.py`.
- `tests/test_matcher_v4.py` (includes a test that runs the whole labelled set).

## Changed
- `modules/jobs/matcher.py`: offer sections end at the next heading-like line; 2+ word headings found at the start of
  flattened paragraphs; "..., X ist von Vorteil" at the end of a list softens the whole list (not languages, not
  years/required); "Ideally, ..." keeps its comma clause; "English or German" = English is enough; education after
  "ohne/without/sans" or in offer/application-document context is ignored; titles in `skilled_unless_beginner`
  (Koch, Staplerfahrer, Verkäufer) are skilled unless the ad welcomes beginners; mojibake repair in `normalise()`;
  gender suffixes (":in", "(m/w/d)") ignored in language detection, ads with too few words get language "unknown";
  "German is a plus" tracked; an Italian/French ad is Hidden even with a German A2 field; long paragraphs show the
  clause as the chip; `MatchResult.likelihood / tier / notes` filled via `likelihood.rate()`; a Good match needs a
  score of at least 65.
- `modules/jobs/models.py`: `MatchResult.likelihood/tier/notes`; listings columns `likelihood, tier, notes`
  (added by `init_db()` on old databases); listings sorted by likelihood first.
- `modules/jobs/regions.py`: "AG" only counts as Aargau where it reads like a place (not "MANPOWER AG").
- `modules/jobs/rules/requirements.json`, `language.json`, `titles.json`: more headings, beginner phrases, education
  and experience patterns, skilled titles (FaGe, Laborant, Mechatroniker, intern/Praktikum, Lehrstelle, ...leitung,
  truck licences C/CE ...), entry titles (newspaper/parcel delivery, Betriebsmitarbeiter, Bauarbeiter, Winterdienst ...).
- Templates `jobs/_card.html` (tier badge + chance bar with reasons), `jobs/index.html` (legend and tier headings on
  the Possible tab), `core/static/style.css` (tier colours), `README.md`.

Not touched: `translate.py`, `glossary.json`, `scan.py`, `routes.py`, `sources/`.
