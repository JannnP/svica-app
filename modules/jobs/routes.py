"""Screens for the Jobs area."""
from __future__ import annotations

import hashlib
from datetime import datetime
import json
import re
from urllib.parse import parse_qs, quote, urlencode, urlparse, urlunparse

from flask import Blueprint, abort, current_app, flash, jsonify, redirect, render_template, request, url_for

from core.db import get_db
from core.settings import get_setting, set_setting
from modules.jobs.matcher import PREVIEW_MARK, load_rules, skill_options
from core import island
from modules.jobs import bg_scan, facts, history, translate
from modules.jobs.models import (Listing, clear_results, list_listings, set_status, source_runs)
from modules.jobs.regions import CANTONS, LANG_NAMES, distance_km, language_region, town_by_name, towns
from modules.jobs.scan import (OLD_DEFAULT_KEYWORDS, families, jobroom_codes_for, keywords_for, rescore_all,
                               store_listings)
from modules.jobs.sources import SearchQuery, all_sources

bp = Blueprint("jobs", __name__, template_folder="templates")
ACCENT = "#2563eb"
M = "jobs"
DEFAULT_ASSISTED = ["English", "no experience", "Quereinsteiger", "sans expérience", "Housekeeping", "Küchenhilfe", "Saison"]
TABS = [("good", "Good match"), ("possible", "Possible"), ("hidden", "Hidden"), ("saved", "Saved"), ("applied", "Applied")]


def prefs() -> dict:
    fams = get_setting(M, "families", None)              # None = all job families
    fams = set(fams) if fams is not None else set(families())
    kws = get_setting(M, "keywords", None)               # None = the words of the chosen job families
    if kws == OLD_DEFAULT_KEYWORDS:
        kws = None
    return {
        "families": fams,
        "custom_keywords": kws is not None,
        "jobroom_occupations": get_setting(M, "jobroom_occupations", True),
        "cantons": get_setting(M, "cantons", None),          # None = all of Switzerland
        "near_town": get_setting(M, "near_town", ""),
        "near_km": get_setting(M, "near_km", 0),
        "skills": set(get_setting(M, "skills", [])),
        "show_hidden": get_setting(M, "show_hidden", False),
        "keywords": kws if kws is not None else keywords_for(fams),
        "assisted_keywords": get_setting(M, "assisted_keywords", DEFAULT_ASSISTED),
    }


def _near_filter(rows, p):
    town = town_by_name(p["near_town"]) if p["near_town"] and p["near_km"] else None
    if not town:
        return rows
    out = []
    for r in rows:
        if r["lat"] is None or r["lon"] is None:
            out.append(r)  # unknown place: keep it rather than lose it
            continue
        d = distance_km(town["lat"], town["lon"], r["lat"], r["lon"])
        if d <= float(p["near_km"]):
            r["distance"] = round(d)
            out.append(r)
    return out


VIEWS = (("", "All jobs"), ("seasonal", "Seasonal"), ("longterm", "Long-term"))
WORKLOADS = (("", "Any workload"), ("60", "60%+"), ("80", "80%+"), ("100", "Full time"))
LIMITED = {"seasonal", "temporary", "on_call"}


def _facets(rows, view: str, housing: bool, workload: str):
    """Filters on the facts read from the ad. An ad that does not say is kept: not knowing is not a reason to hide it."""
    min_wl = int(workload) if workload.isdigit() else 0
    out = []
    for r in rows:
        f = r.get("facts") or {}
        tags = set((f.get("contract") or {}).get("all") or [])
        if view == "seasonal" and tags and not tags & LIMITED:
            continue
        if view == "longterm" and tags & LIMITED and "permanent" not in tags:
            continue
        if housing and (f.get("housing") or {}).get("value") not in ("offered", "paid", "possible"):
            continue
        wl = f.get("workload")
        if min_wl and wl and wl["max"] < min_wl:
            continue
        out.append(r)
    return out


@bp.route("/")
def index():
    conn = get_db()
    p = prefs()
    tab = request.args.get("tab", "good")
    view = request.args.get("view", "") if request.args.get("view") in ("seasonal", "longterm") else ""
    housing = request.args.get("housing") == "1"
    workload = request.args.get("wl", "") if request.args.get("wl") in ("60", "80", "100") else "" 
    cantons = set(p["cantons"]) if p["cantons"] is not None else None
    if tab in ("saved", "applied"):
        rows = list_listings(conn, None, cantons, status=tab)
    elif tab == "hidden" and not p["show_hidden"]:
        rows = []
    else:
        rows = list_listings(conn, {tab}, cantons)
    rows = _facets(_near_filter(rows, p), view, housing, workload)
    _add_translations(conn, rows)
    _card_view(rows)
    rows = group_rows(rows)
    # Tab counts count jobs, not ads: the same job in 15 places is one.
    narrow = lambda rs: group_rows(_facets(rs, view, housing, workload))
    counts = {b: len(narrow(list_listings(conn, {b}, cantons))) for b in ("good", "possible", "hidden")}
    counts["saved"] = len(narrow(list_listings(conn, None, cantons, status="saved")))
    counts["applied"] = len(narrow(list_listings(conn, None, cantons, status="applied")))
    auto = [s for s in all_sources() if s.mode == "auto"]
    runs = source_runs(conn)
    done = [runs[s.id] for s in auto if s.id in runs]
    scan = {
        "last": max((r["ran_at"] for r in done), default=None),
        "ads": sum(r["count"] or 0 for r in done if not r["error"]),
        "broken": [s.name for s in auto if s.id in runs and runs[s.id]["error"]],
        "sources": [(s, runs.get(s.id)) for s in auto],
    }
    return render_template("jobs/index.html", active=M, accent=ACCENT, rows=rows, tab=tab, tabs=TABS,
                           counts=counts, p=p, scan=scan, cantons=CANTONS, view=view, housing=housing, workload=workload,
                           views=VIEWS, workloads=WORKLOADS)


# Order of the evidence tags on a card: what speaks against the ad first, then language fit, then the rest.
# "Entry-level job: <title>" only repeats the title, so it goes last.
_REASON_ORDER = {"problem": 0, "cap": 1}
_GROUP_ORDER = {"scam": 0, "ad_language": 1, "language": 2, "experience": 3, "skill": 4, "title": 9}
CARD_TAGS = 3  # evidence tags shown before "more"


def _card_view(rows) -> None:
    """Fields the job card needs: region name, short site name, and the evidence split into shown / more."""
    for r in rows:
        r["lang_region"] = language_region(r["location"], r["canton"])
        r["region_name"] = LANG_NAMES.get(r["lang_region"] or "", "")
        host = urlparse(r["url"]).netloc.lower()
        r["site"] = host[4:] if host.startswith("www.") else host
        ordered = sorted(r["reasons"], key=lambda x: (_REASON_ORDER.get(x["effect"], 2), _GROUP_ORDER.get(x["group"], 5)))
        r["top_reasons"], r["more_reasons"] = ordered[:CARD_TAGS], ordered[CARD_TAGS:]
        r["fact_chips"] = facts.chips(r.get("facts") or {})


_GENDER_RE = re.compile(r"\(?\b[mwfd]\s*/\s*[mwfdx](\s*/\s*[mwfdx])?\b\)?", re.I)
_POSTCODE_RE = re.compile(r"^\d{4}\s+")


def _norm_title(title: str) -> str:
    """'Crew Member (m/f/d)' and 'crew member' are the same job."""
    t = _GENDER_RE.sub(" ", title or "").lower()
    return re.sub(r"[^\w%]+", " ", t).strip()


def group_rows(rows: list[dict]) -> list[dict]:
    """Same company + same title + same group = one job offered in several places.
    Done at display time only; every ad stays its own row in the database.
    A row with several places gets r["locations"] (best first, nearest first if a home town is set) and r["n"].
    Ads without a company name are never merged: we cannot tell they are the same employer."""
    groups: dict[tuple, dict] = {}
    out: list[dict] = []
    for r in rows:
        company = (r["company"] or "").strip().lower()
        if not company:
            out.append(r)
            continue
        key = (company, _norm_title(r["title"]), r["bucket"])
        g = groups.get(key)
        if g is None:
            groups[key] = g = r  # rows arrive best first, so the first one carries the group's score
            g["locations"] = [r]
            out.append(r)
        else:
            g["locations"].append(r)
            g["is_new"] = g.get("is_new") or r.get("is_new")
    for g in groups.values():
        locs = g["locations"]
        g["n"] = len(locs)
        if len(locs) > 1:
            locs.sort(key=lambda x: (x.get("distance", 10**6), -(x["likelihood"] or 0), _POSTCODE_RE.sub("", x["location"] or "")))
            names = [_POSTCODE_RE.sub("", x["location"] or "") or "Place unknown" for x in locs]
            g["places"] = list(dict.fromkeys(names))  # same town twice is listed once
            regions = list(dict.fromkeys(x["region_name"] for x in locs if x.get("region_name")))
            g["region_name"] = regions[0] if len(regions) == 1 else ("Several regions" if regions else "")
    return out


def _add_translations(conn, rows) -> None:
    """English title and chips from the translation cache (looked up only; translated at scan time)."""
    wanted: dict[str, set] = {}
    plan = []
    for r in rows:
        texts = translate.listing_texts(r["title"], r["reasons"])
        langs = {t: translate.text_lang(t, r.get("ad_language")) for t in texts}
        for t, lang in langs.items():
            if lang:
                wanted.setdefault(lang, set()).add(t)
        plan.append((r, langs))
    found = {lang: translate.cached(conn, texts, lang) for lang, texts in wanted.items()}
    for r, langs in plan:
        en = {t: found.get(lang, {}).get(t) for t, lang in langs.items() if lang}
        en = {k: v for k, v in en.items() if v}
        t = en.get(r["title"])
        r["title_en"] = t if t and t.strip().lower() != r["title"].strip().lower() else None
        for x in r["reasons"]:
            x["en"] = translate.english_chip(x["phrase"], en)
        r["can_translate"] = r.get("ad_language") in translate.LANGS


@bp.post("/<int:listing_id>/translate")
def translate_ad(listing_id: int):
    conn = get_db()
    row = conn.execute("SELECT text, ad_language FROM listings WHERE id = ?", (listing_id,)).fetchone()
    if not row:
        return jsonify({"error": "Ad not found"}), 404
    lang = row["ad_language"]
    if not translate.available(lang):
        return jsonify({"error": "Translation models are not installed. Download them on the Filters page."}), 409
    try:
        text = translate.translate(conn, [row["text"] or ""], lang).get(row["text"] or "", "")
    except Exception as exc:  # noqa: BLE001
        return jsonify({"error": f"Translation failed: {exc}"}), 500
    return jsonify({"text": text, "lang": translate.NAMES.get(lang, lang)})


@bp.post("/translation/download")
def translation_download():
    translate.download_in_background()
    return redirect(url_for("jobs.filters") + "#translation")


@bp.get("/translation/status")
def translation_status():
    return jsonify({**translate.status, "installed": translate.installed_langs(),
                    "size_mb": round(translate.models_size_mb()), "libraries": translate.libraries_ok()})


@bp.post("/clear")
def clear():
    n = clear_results(get_db())
    flash(f"Cleared {n} ads. Saved and Applied ads were kept. Press Scan to fetch new ones.", "info")
    return redirect(url_for("jobs.index"))


@bp.post("/scan")
def scan():
    """Start a scan in the background. The page does not wait: the island at the top shows progress.
    The scan menu sends `sel=1` and the ticked `sources`; that choice is remembered. A bare POST uses the remembered one."""
    p = prefs()
    auto = [s for s in all_sources() if s.mode == "auto"]
    chosen = set(request.form.getlist("sources"))
    if request.form.get("sel") and chosen:
        set_setting(M, "scan_skip", [s.id for s in auto if s.id not in chosen])   # new sites stay switched on
    skip = set(get_setting(M, "scan_skip", []))
    sources = [s for s in auto if s.id in chosen] if request.form.get("sel") else [s for s in auto if s.id not in skip]
    fetch = request.headers.get("X-Requested-With") == "fetch"
    if not sources:
        if fetch:
            return jsonify({"started": False, "error": "Choose at least one site to scan.", **island.snapshot()}), 400
        flash("Choose at least one site to scan.", "error")
        return redirect(request.referrer or url_for("jobs.index"))
    query = SearchQuery(keywords=p["keywords"], cantons=sorted(p["cantons"]) if p["cantons"] else [],
                        occupations=jobroom_codes_for(p["families"]) if p["jobroom_occupations"] else [])
    busy = island.running_kind()   # one background task at a time (a scan or a career-page check)
    started = busy is None and bg_scan.start(current_app.config["DB_PATH"], sources, p["skills"], query, p["families"])
    if fetch:
        return jsonify({"started": started, **island.snapshot()}), 202 if started else 200
    flash("Scan started. Progress is shown at the top." if started else
          "A scan is already running." if busy == "scan" else "Wait until the career-page check is done.", "info")
    return redirect(request.referrer or url_for("jobs.index"))


def scan_menu() -> list[dict]:
    """Sites for the Scan menu, grouped, with the remembered choice and each site's last result."""
    from modules.jobs.home import ago
    from modules.jobs.sources import DEFAULT_GROUP, GROUPS

    conn = get_db()
    skip = set(get_setting(M, "scan_skip", []))
    runs = source_runs(conn)
    titles = {g: (t, d) for g, t, d in GROUPS}
    out: dict[str, dict] = {g: {"id": g, "title": t, "hint": d, "sites": []} for g, t, d in GROUPS}
    for src in all_sources():
        if src.mode != "auto":
            continue
        run = runs.get(src.id)
        if not run:
            status, bad = "not scanned yet", False
        elif run["error"]:
            status, bad = history.short_error(run["error"]), True
        else:
            status, bad = f"{run['count']} ad{'s' if run['count'] != 1 else ''} · {ago(run['ran_at'])}", False
        gid = src.group if src.group in titles else DEFAULT_GROUP
        out[gid]["sites"].append({"id": src.id, "name": src.name, "checked": src.id not in skip,
                                  "status": status, "bad": bad})
    return [g for g in out.values() if g["sites"]]


island.register("scan", bg_scan.snapshot, bg_scan.dismiss)


@bp.get("/scan/status")
def scan_status():
    resp = jsonify(bg_scan.snapshot())
    resp.headers["Cache-Control"] = "no-store"
    return resp


@bp.post("/scan/dismiss")
def scan_dismiss():
    bg_scan.dismiss()
    return jsonify(bg_scan.snapshot())


@bp.app_context_processor
def inject_scan_island():
    """Every page gets the scan island: it starts from the current state, then app.js keeps it up to date."""
    return {"scan_menu": scan_menu, "scan_island": {"status_url": url_for("island_status"), "dismiss_url": url_for("island_dismiss"),
                            "jobs_url": url_for("jobs.index"), "runs_url": url_for("jobs.scan_runs"), "state": island.snapshot()}}


@bp.get("/scans")
def scan_runs():
    conn = get_db()
    names = {s.id: s.name for s in all_sources()}
    streaks = [(names.get(k, k), n) for k, n in history.failing_streaks(conn).items() if n >= 2]
    return render_template("jobs/scans.html", active=M, accent=ACCENT, runs=history.list_runs(conn),
                           streaks=sorted(streaks, key=lambda x: -x[1]))


@bp.get("/scans/<int:run_id>")
def scan_run(run_id: int):
    run = history.get_run(get_db(), run_id)
    if not run:
        abort(404)
    return render_template("jobs/scan_run.html", active=M, accent=ACCENT, run=run)


@bp.post("/<int:listing_id>/status")
def status(listing_id: int):
    value = request.form.get("status") or None
    set_status(get_db(), listing_id, None if value == "clear" else value)
    return _back(f"loc-{listing_id}")


@bp.post("/status")
def status_many():
    """'Not for me' on a job that is offered in several places hides all of them."""
    value = request.form.get("status") or None
    conn = get_db()
    for lid in request.form.getlist("ids"):
        if lid.isdigit():
            set_status(conn, int(lid), None if value == "clear" else value)
    return _back("")


def _back(anchor: str):
    """Back to the list the click came from, scrolled to the ad (and its place list kept open)."""
    target = (request.referrer or url_for("jobs.index")).split("#")[0]
    return redirect(target + (f"#{anchor}" if anchor else ""))


@bp.route("/filters", methods=["GET", "POST"])
def filters():
    conn = get_db()
    if request.method == "POST":
        f = request.form
        old = prefs()
        chosen = f.getlist("cantons")
        set_setting(M, "cantons", None if (f.get("all_switzerland") or len(chosen) == len(CANTONS)) else chosen)
        set_setting(M, "near_town", f.get("near_town", "").strip())
        set_setting(M, "near_km", int(f.get("near_km") or 0))
        skills = set(f.getlist("skills"))
        set_setting(M, "skills", sorted(skills))
        set_setting(M, "show_hidden", bool(f.get("show_hidden")))
        fams = set(f.getlist("families")) or set(families())
        set_setting(M, "families", None if fams == set(families()) else sorted(fams))
        set_setting(M, "jobroom_occupations", bool(f.get("jobroom_occupations")))
        kws = [k.strip() for k in f.get("keywords", "").splitlines() if k.strip()]
        # unchanged default words follow the job types; words you typed yourself are kept as they are
        set_setting(M, "keywords", None if (not kws or kws == keywords_for(old["families"])) else kws)
        akws = [k.strip() for k in f.get("assisted_keywords", "").splitlines() if k.strip()]
        set_setting(M, "assisted_keywords", akws or DEFAULT_ASSISTED)
        msg = "Filters saved."
        # Only skills and job types change how an ad is scored; places, words and the Hidden tab apply at once.
        if skills != set(old["skills"]) or fams != set(old["families"]):
            n = rescore_all(conn, skills, fams)
            if n:
                msg += f" {n} ads re-checked with your new skills and job types."
        flash(msg, "success")
        return redirect(url_for("jobs.index"))
    by_lang: dict[str, list] = {}
    for code, c in CANTONS.items():
        by_lang.setdefault(c["lang"], []).append((code, c["name"]))
    return render_template("jobs/filters.html", active=M, accent=ACCENT, p=prefs(), by_lang=by_lang,
                           lang_names=LANG_NAMES, skills=skill_options(), families=families(),
                           tr={"installed": translate.installed_langs(), "size_mb": round(translate.models_size_mb()),
                               "libraries": translate.libraries_ok(), "status": translate.status,
                               "names": translate.NAMES, "langs": translate.LANGS},
                           town_names=sorted(t["name"] for t in towns()))


@bp.post("/rescore")
def rescore():
    load_rules.cache_clear()
    p = prefs()
    n = rescore_all(get_db(), p["skills"], p["families"])
    flash(f"Re-checked {n} ads with the current rules.", "info")
    return redirect(url_for("jobs.index"))


BOOKMARKLET = r"""(function(){var re=/(\/vacancies\/detail\/|\/jobs\/detail\/|\/offres-emplois\/detail\/|\/stellenangebote\/detail\/|viewjob|rc\/clk|jk=|jv-details|\/job\/|\/stellenangebot\/|\/jobs\/[^\/?#]+--)/i;var here=location.href.split('#')[0];var items=[],seen={};var detail=re.test(location.pathname+location.search)&&!/[?&](term|q|keywords)=/.test(location.search);if(!detail){[].slice.call(document.querySelectorAll('a[href]')).forEach(function(a){var u=a.href.split('#')[0];if(!re.test(u)||seen[u])return;seen[u]=1;var c=a.closest('article,li,[data-cy],[class*=card],[class*=Card]')||a.parentElement;var t=(a.innerText||'').trim();if(!t)return;items.push({title:t.slice(0,200),text:(c?c.innerText:t).slice(0,3000),url:u});});}if(detail||items.length<2){var h=document.querySelector('h1');var m=document.querySelector('main')||document.body;items=[{title:(h?h.innerText:document.title).trim().slice(0,200),text:m.innerText.slice(0,20000),url:here}];}var f=document.createElement('form');f.method='POST';f.action='IMPORT_URL';f.target='_blank';var i=document.createElement('input');i.type='hidden';i.name='payload';i.value=JSON.stringify({page:here,items:items});f.appendChild(i);document.body.appendChild(f);f.submit();f.remove();})();"""


@bp.route("/assisted")
def assisted():
    p = prefs()
    words = p["assisted_keywords"]
    places = [CANTONS[c]["name"] for c in sorted(p["cantons"])] if p["cantons"] else []
    month = datetime.now().month
    groups = {"main": [], "season": [], "later": []}
    for s in all_sources():
        if s.mode != "assisted":
            continue
        # One link per word (and place); the page swaps the button's link when you pick another word.
        urls = {f"{w}|{pl}": s.search_url(w, pl) for w in words for pl in (places or [""])} if s.has_search else {}
        groups.get(s.group, groups["main"]).append({"site": s, "urls": urls, "hiring_now": month in s.hiring_months})
    groups["season"].sort(key=lambda x: not x["hiring_now"])  # sites hiring this month first
    import_url = request.host_url.rstrip("/") + url_for("jobs.import_ads")
    bookmarklet = "javascript:" + quote(BOOKMARKLET.replace("IMPORT_URL", import_url), safe="()[]{}=;:,.'!*/?&+-_~$")
    return render_template("jobs/assisted.html", active=M, accent=ACCENT, groups=groups, words=words, places=places,
                           bookmarklet=bookmarklet)


# ---- Import from the browser bookmark ------------------------------------------------------

SITE_IDS = [("jobs.ch", "jobsch"), ("jobup.ch", "jobup"), ("hotelcareer", "hotelcareer"),
            ("indeed.", "indeed"), ("europa.eu", "eures")]


def _source_for(url: str) -> str:
    host = urlparse(url).netloc.lower()
    for key, sid in SITE_IDS:
        if key in host:
            return sid
    return "manual"


def _normalise_url(url: str) -> str:
    u = urlparse(url)
    q = parse_qs(u.query)
    keep = {k: v for k, v in q.items() if k in ("jk", "vjk")}  # Indeed keeps the ad id in the query
    return urlunparse((u.scheme, u.netloc.lower(), u.path.rstrip("/"), "", urlencode(keep, doseq=True), ""))


def parse_import(payload) -> list[Listing]:
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise ValueError("payload must be an object with an 'items' list")
    out = []
    # The bookmark sends several items only from a results list; those are short previews of each ad.
    from_list = len(payload["items"]) > 1
    for it in payload["items"][:200]:
        if not isinstance(it, dict):
            continue
        url, title, text = it.get("url"), (it.get("title") or "").strip(), it.get("text") or ""
        if not isinstance(url, str) or not re.match(r"https?://", url) or not title:
            continue
        url = _normalise_url(url)
        title = title.splitlines()[0][:200]
        sid = hashlib.sha1(url.encode()).hexdigest()[:16]
        if from_list:
            text = f"{text}\n{PREVIEW_MARK}"
        out.append(Listing(source=_source_for(url), source_id=sid, title=title, company=str(it.get("company") or ""),
                           location=str(it.get("location") or ""), canton=None, text=str(text)[:20000], url=url))
    if not out:
        raise ValueError("no usable ads in payload")
    return out


@bp.post("/import")
def import_ads():
    raw = request.form.get("payload") if request.form else None
    try:
        payload = json.loads(raw) if raw is not None else request.get_json(force=True, silent=True)
        listings = parse_import(payload)
    except (ValueError, TypeError) as exc:
        if raw is not None:
            return render_template("jobs/import_done.html", active=M, accent=ACCENT, error=str(exc), rows=[]), 400
        return jsonify({"error": str(exc)}), 400
    conn = get_db()
    p = prefs()
    new = store_listings(conn, listings, p["skills"], p["families"])
    ids = [(l.source, l.source_id) for l in listings]
    rows = [r for r in list_listings(conn, None, None, include_not_for_me=True) if (r["source"], r["source_id"]) in set(ids)]
    _add_translations(conn, rows)
    _card_view(rows)
    if raw is not None:
        return render_template("jobs/import_done.html", active=M, accent=ACCENT, rows=rows, new=new, error=None), 201
    return jsonify({"imported": len(listings), "new": new}), 201


@bp.app_template_filter("duration")
def _duration(secs) -> str:
    if secs is None:
        return "–"
    secs = int(round(secs))
    return f"{secs} s" if secs < 60 else f"{secs // 60} min {secs % 60} s"
