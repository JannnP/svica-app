# SVICA

A personal app for moving to Switzerland. It runs on your own PC and opens in your browser.

Areas (left menu, one colour each):

- **Jobs** (blue): scans Swiss job sites and sorts ads into Good match, Possible and Hidden.
- **Hidden jobs** (amber): watch brands, hotels, ski resorts, airports/logistics, farms, cleaning firms and agencies to watch and apply to directly.
- **Apartments** (green): coming next.

## Start it (Windows)

1. Get the code: on GitHub press **Code > Download ZIP** and unzip it, or run `git clone https://github.com/JannnP/svica-app.git`.
2. Install Python 3.11 or newer from https://www.python.org/downloads/ (tick "Add python.exe to PATH").
3. Double-click `start.bat` in the app folder. The first start takes a minute: it creates a `.venv` folder and
   installs what the app needs from `requirements.txt`. Your browser then opens at http://127.0.0.1:5077.
4. Close the black window to stop the app. Double-click `start.bat` again next time.

Everything stays on your PC: your saved jobs and settings live in `data/svica.db`, which is created on first start
and is not part of the repository. The app only listens on 127.0.0.1, so nobody else on your network can open it.

The matching rules are tuned for one kind of job seeker: English speaker, German at A2 at most, no Swiss
qualifications or work experience. Change the word lists in `modules/jobs/rules/` to fit someone else.

## How matching works

Every ad is split into lines and sections ("Your profile", "Ihr Profil", "Votre profil" ... and "We offer", "Wir bieten" ...).
The requirement lines it found are shown on the ad: green = fine for you, red = a problem, yellow = unsure.

- **Hidden**: a hard requirement: a degree, apprenticeship or diploma (EFZ, CFC, AFP, Bachelor...), experience written as
  years or as a must ("mind. 2 Jahre", "Erfahrung erforderlich", "wir suchen erfahrene ..."), specialist tools or knowledge
  (SAP, Power BI, "advanced/fundierte Kenntnisse"), German above B1, fluent/"sehr gut" German, French above A1, or a skilled
  job title (manager, specialist, Fachmann, chef de...). Only "... is an advantage / von Vorteil / un atout" in the same
  line makes a requirement OK. Kept, never deleted; switch on "Show Hidden" in Filters.
- **Soft requirements** (since 2026-12-01) make an ad a **Long shot with the reason shown** instead of hiding it, but only
  where the job allows it: a plain "Erfahrung" line, Job-Room's "more than 1 year" or "Deutsch B1 / gute Deutschkenntnisse"
  in an entry-level job with little talking (cleaning, kitchen, warehouse, factory, farm), a plain "Französischkenntnisse"
  in a German ad or area, an ad in French/Italian for such a job. Jobs with customers and skilled titles keep the hard rules.
  Each costs 15 points (`soft_*` in `rules/likelihood.json`), and Job-Room's own occupation group (9xx = elementary work)
  now counts as entry-level evidence. WhatsApp/Telegram alone is a -10 note, not a scam sign (fees, crypto, "no interview"
  still are).
- **Good match**: no hard requirement, plus proof it is an entry-level job (an entry-level title such as Küchenhilfe,
  room attendant, Kommissionierer, Erntehelfer, or "no experience needed" / "Quereinsteiger willkommen"), plus OK
  languages (ad in English, "English is enough", or German stated at A1/A2 only), or an ad in German for a job with little
  talking that says outright "no experience needed" (German level unknown, but nobody tests it for a dishwasher).
- **Possible**: everything else, e.g. an ad in German that never says English is fine, or a list-page preview
  sent with the bookmark (open the ad and send it again for a full check). Possible is **ranked by your chance**
  (a score from 0 to 100, shown as a bar with the reasons under each ad) and split into colours:
  **Likely** (teal), **Maybe** (amber), **Long shot** (orange). Ads below 30 move to Hidden as "Very unlikely".
  The points (English ad +20, no experience needed +20, ad in German for a job with customers -25 ...) are in
  `modules/jobs/rules/likelihood.json`.

Ads written in French (or Italian) that never say English is enough are Hidden ("Ad is in French: French almost certainly needed"); ads written in German without a stated German level stay Possible.

**English translation** (free, offline): on Filters press *Download translation models* once (about 300 MB download, 340 MB on disk, Argos Translate models run with ctranslate2). Titles and chips of German, French and Italian ads are then shown in English (original in grey / on hover), and *Show translated ad* translates a whole ad on this PC. Nothing is sent anywhere. Command line: `.venv\Scripts\python -m modules.jobs.translate`.

**Test set of real ads**: `tests/realset/` holds 842 real Job-Room and PROMAN ads (downloaded 2026-11-29), each
labelled by reading it (out of reach / good / likely / maybe / long shot). `.venv\Scripts\python -m tests.realset.evaluate`
shows how the rules do on them, `python -m tests.realset.review --wrong` lists disagreements, and the test suite fails
if an out-of-reach ad is ever shown. `python -m tests.realset.fetch_realset` adds newer ads.
The downloaded ads are not in the repository (they contain recruiters' names and contact details), so on a fresh
copy that test is skipped until you run `fetch_realset`.

**Clear results** on the Jobs page deletes every ad except Saved and Applied ones.

Ads with scam warning signs (WhatsApp contact, fees, too-good pay) get a red warning and are never a Good match.

Filters > **Job types** chooses which job families count as entry-level and which words Scan searches for.
The word lists live in `modules/jobs/rules/*.json` (`titles.json`, `requirements.json`, `language.json`, `families.json`).
Edit them, then press **Re-check all ads**.

**Facts about the job** (since 2026-12-01, `modules/jobs/facts.py`): every ad is also read for housing (offered / paid /
possible / none, from "Personalunterkunft", "logement", "staff accommodation"...), contract (seasonal, temporary, permanent,
hourly/on call), workload, start date, pay when stated, "must live in Switzerland" and permit wording. They show as chips
on the card and never change the chance score. Job-Room's own fields (workload, start, short/permanent, end date) are kept
and win over wording. For EU/EFTA citizens a permit mention is only a note.

**Closed ads**: every scan asks each site what is online now. Ads a sitemap or list page no longer shows twice in a row, or
whose own end date has passed, are marked Closed and leave the lists (unless Saved or Applied). A list far shorter than
what is stored is ignored, so a broken site cannot close everything.

## Job sites

| Site | How |
| --- | --- |
| Job-Room (government) | Scanned automatically |
| PROMAN | Scanned automatically (settings in `modules/jobs/sources/sites.json`) |
| McDonald's (in English), Lidl, Coop, Migros group incl. Denner, Randstad, Manpower | Scanned automatically from the job list each site publishes for Google (its sitemap), following robots.txt. Skilled titles (manager, Elektriker...) are skipped without being opened; up to 30 new ads per site per scan are read, entry-level titles first, the rest in later scans. Settings under `sitemap_sites` in `sites.json`. Coop's ad pages show only title, place and workload, so Coop ads are judged on the title alone and never count as a Good match |
| HotelGastroJobs, Swiss Post, SPAR, Honegger, Bell Food Group (Swiss ads only), Zermatt Bergbahnen, Davos Klosters Bergbahnen / Mountain Hotels | Scanned automatically from their job sitemap, following robots.txt (checked 2026-12-01: no terms against reading). Settings under `sitemap_sites` in `sites.json`; `skip_text` drops foreign ads |
| ZFV | Scanned automatically from its job board list pages (job.zfv.ch) |
| ValJob | Switched off: its terms forbid robots. Browse https://www.valjob.ch/liste-des-annonces/ and use the **Send to SVICA** bookmark |
| jobs.ch, jobup.ch, hotelcareer.ch, Indeed, EURES, Coople, SkiJobs.com/Natives, BestSkiJobs, Adecco, agrarjobs.ch | Their rules forbid bots. Open the ready-made searches on "jobs.ch, jobup.ch and more" and click the **Send to SVICA** bookmark on a results page or an ad |

If a site changes its pages, its badge turns red ("needs fixing"); the other sites keep working.

A full Scan now takes a few minutes (about 1 second between pages on each site, to be polite).

## For developers

- `core/` menu, colours, settings, database. `modules/<name>/` one folder per area, each exposing `MODULE` in `__init__.py`.
- Add an area: create `modules/<name>/__init__.py` with a `Module(...)` and a Flask blueprint. Nothing else changes.
- Add a job site: one file in `modules/jobs/sources/` returning `Listing` objects, registered in `all_sources()`.
- Tests: `.venv\Scripts\python -m pytest`
