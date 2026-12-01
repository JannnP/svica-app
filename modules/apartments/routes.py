"""Screens for the Apartments area."""
from __future__ import annotations

import json
import re
from urllib.parse import quote

from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, url_for

from core.db import get_db
from core.settings import get_setting, set_setting
from modules.apartments import filters as flt, models, runner, sites, targets
from modules.apartments.facts import KINDS
from modules.apartments.scoring import PROFILES, Settings, assess
from modules.jobs.regions import CANTONS, LANG_NAMES, town_by_name

bp = Blueprint("apartments", __name__, template_folder="templates")
ACCENT = "#16a34a"
M = "apartments"
TABS = [("good", "Good match"), ("possible", "Possible"), ("hidden", "Hidden"), ("saved", "Saved"), ("progress", "In progress"),
        ("gone", "No longer listed")]
STATUS_LABELS = {"saved": "Saved", "contacted": "Contacted", "viewing": "Viewing", "applied": "Applied", "not_for_me": "Not for me"}
KIND_LABELS = {"flat": "Flat", "studio": "Studio", "room": "Room", "shared": "Shared flat", "house": "House",
               "serviced": "Serviced apartment", "staff": "Staff housing", "other": "Not a home"}


def prefs() -> dict:
    return {
        "profile": get_setting(M, "profile", "season"),
        "max_rent": get_setting(M, "max_rent", 0),
        "income": get_setting(M, "income", 0),
        "people": get_setting(M, "people", 1),
        "start": get_setting(M, "start", ""),
        "targets_raw": get_setting(M, "targets_raw", ""),
        "show_hidden": get_setting(M, "show_hidden", True),
    }


def _settings(p: dict, f: flt.Filters | None = None) -> Settings:
    """My situation (Filters page) with the search's own limits on top."""
    f = f or flt.Filters()
    return Settings(profile=p["profile"], max_rent=int(f.rent_max_pp or p["max_rent"] or 0), income=int(p["income"] or 0),
                    people=max(1, int(f.people or p["people"] or 1)), start=f.move_from or p["start"] or "")


def _chosen(all_t: list[dict], key: str | None) -> list[dict]:
    """The target picked in the page, or all of them (a flat is then measured to the nearest)."""
    if key:
        one = [t for t in all_t if t["id"] == key]
        if one:
            return one
    return all_t


def current_search(conn, wanted: int | None = None) -> dict:
    """The search shown now: the one asked for, else the last one used, else the first. A first search is made
    on first use, so adding a flat never fails for lack of one."""
    sid = wanted or get_setting(M, "current_search", None)
    s = models.get_search(conn, sid)
    if not s:
        rows = models.list_searches(conn)
        if rows:
            s = models.get_search(conn, rows[0]["id"])
        else:
            s = models.get_search(conn, models.create_search(conn, "My search", flt.to_dict(flt.Filters())))
    if s["id"] != get_setting(M, "current_search", None):
        set_setting(M, "current_search", s["id"])
    return s


def scored_rows(conn, key: str | None = None, search: dict | None = None):
    """Every flat of the search with its score. Flats that do not fit the search's filters are left out and counted."""
    p = prefs()
    search = search or current_search(conn)
    f = flt.from_dict(search["filters"])
    s = _settings(p, f)
    all_t = targets.all_targets(conn)
    use = _chosen(all_t, key)
    hits = models.search_hits(conn, search["id"])
    run = models.latest_run(conn, search["id"])
    first_run = models._first_run_id(conn, search["id"])
    rows, excluded = [], 0
    for r in models.list_apartments(conn, list(hits)):
        h = hits[r["id"]]
        if flt.matches(r, f):
            excluded += 1
            continue
        res = assess(r, s, use)
        r["res"] = res
        r["gone_at"] = h["gone_at"]
        r["is_new_run"] = bool(run and h["first_run"] == run["id"] and run["id"] != first_run)
        r["kind_label"] = KIND_LABELS.get(r["kind"], "Flat")
        # what speaks against first, then the rest; the distance is already on its own line
        ordered = sorted(res.reasons, key=lambda x: (x.group == "distance", {"problem": 0, "cap": 1}.get(x.effect, 2)))
        r["top"], r["more"] = ordered[:3], ordered[3:]
        r["site"] = sites.name_for(r["source"])
        rows.append(r)
    order = {"good": 0, "likely": 1, "maybe": 2, "long_shot": 3, "": 4}
    # best fit first; among equal scores the cheaper one (per person) comes first
    rows.sort(key=lambda r: (order.get(r["res"].tier, 4), -r["res"].score, r["res"].per_person or 10**6, -r["id"]))
    return rows, all_t, p, excluded


def _tab_rows(rows, tab: str):
    live = [r for r in rows if not r["gone_at"]]
    if tab in ("good", "possible", "hidden"):
        return [r for r in live if r["res"].bucket == tab and r["status"] != "not_for_me"]
    if tab == "saved":
        return [r for r in rows if r["status"] == "saved"]
    if tab == "gone":
        return [r for r in rows if r["gone_at"] and r["status"] != "not_for_me"]
    return [r for r in rows if r["status"] in models.IN_PROGRESS]


def _ago(iso: str | None) -> str:
    from modules.jobs.home import ago
    return ago(iso) if iso else "never"


@bp.route("/")
def index():
    conn = get_db()
    search = current_search(conn, request.args.get("search", type=int))
    key = request.args.get("target") or None
    tab = request.args.get("tab", "good")
    rows, all_t, p, excluded = scored_rows(conn, key, search)
    counts = {t: len(_tab_rows(rows, t)) for t, _ in TABS}
    if tab == "good" and not counts["good"] and counts["possible"]:
        tab = "possible"
    shown = _tab_rows(rows, tab)
    _run0 = models.open_run(conn, search["id"])
    _unch = (models.unchecked_ids(conn, search["id"], _run0["id"], set(), models.run_pages(conn, _run0["id"]))
             if _run0 else set())
    for r in rows:
        r["unchecked"] = r["id"] in _unch
    if tab == "hidden" and not p["show_hidden"]:
        shown = []
    housing = len(targets.jobs_with_housing(conn, 200))
    run = models.open_run(conn, search["id"])
    run_pages = models.run_pages(conn, run["id"]) if run else set()
    sent = sum(1 for h in models.search_hits(conn, search["id"]).values() if run and h["last_run"] == run["id"])
    unchecked = models.unchecked_ids(conn, search["id"], run["id"], set(), run_pages) if run else set()
    searches = models.list_searches(conn)
    for sr in searches:
        sr["summary"] = flt.summary(flt.from_dict(sr["filters"]))
        sr["ago"] = _ago(sr["last_run_at"])
    return render_template("apartments/index.html", active=M, accent=ACCENT, rows=shown, tab=tab, tabs=TABS,
                           counts=counts, p=p, targets=all_t, target_key=key, housing=housing,
                           status_labels=STATUS_LABELS, search=search, searches=searches, excluded=excluded,
                           summary=flt.summary(flt.from_dict(search["filters"])), run=run, run_sent=sent,
                           run_pages=len(run_pages), unchecked=len(unchecked))


@bp.route("/search/new", methods=["GET", "POST"])
def search_new():
    conn = get_db()
    if request.method == "POST":
        f = flt.from_form(request.form)
        name = request.form.get("name", "").strip() or flt.summary(f)[:60]
        sid = models.create_search(conn, name, flt.to_dict(f))
        set_setting(M, "current_search", sid)
        flash("Search saved. Open the sites and send flats to fill it.", "success")
        return redirect(url_for("apartments.find"))
    return _search_form(None, flt.Filters(), "")


@bp.route("/search/<int:search_id>", methods=["GET", "POST"])
def search_edit(search_id: int):
    conn = get_db()
    search = models.get_search(conn, search_id)
    if not search:
        flash("That search no longer exists.", "error")
        return redirect(url_for("apartments.index"))
    if request.method == "POST":
        f = flt.from_form(request.form)
        models.update_search(conn, search_id, request.form.get("name", "").strip() or flt.summary(f)[:60], flt.to_dict(f))
        set_setting(M, "current_search", search_id)
        flash("Search saved. Results follow the new filters at once.", "success")
        return redirect(url_for("apartments.index", search=search_id))
    return _search_form(search, flt.from_dict(search["filters"]), search["name"])


def _search_form(search, f: flt.Filters, name: str):
    from modules.jobs.regions import towns
    by_lang: dict[str, list] = {}
    for code, c in CANTONS.items():
        by_lang.setdefault(c["lang"], []).append((code, c["name"]))
    return render_template("apartments/search_form.html", active=M, accent=ACCENT, search=search, f=f, name=name,
                           kind_choices=flt.KIND_CHOICES, by_lang=by_lang, lang_names=LANG_NAMES,
                           town_names=sorted(t["name"] for t in towns()))


@bp.post("/search/<int:search_id>/delete")
def search_delete(search_id: int):
    models.delete_search(get_db(), search_id)
    if get_setting(M, "current_search", None) == search_id:
        set_setting(M, "current_search", None)
    flash("Search deleted. The flats it found stay in your other searches.", "info")
    return redirect(url_for("apartments.index"))


@bp.post("/search/<int:search_id>/rerun")
def search_rerun(search_id: int):
    """Re-search: automatic sources run in the background; manual ones open a run you fill with the bookmark."""
    conn = get_db()
    if not models.get_search(conn, search_id):
        return redirect(url_for("apartments.index"))
    set_setting(M, "current_search", search_id)
    runner.start(current_app.config["DB_PATH"], search_id)
    if sites.AUTO_SOURCES:
        flash("Searching. Progress shows on this page.", "info")
        return redirect(url_for("apartments.index", search=search_id))
    flash("Re-search started. Open the sites, send the flats, then press Finish.", "info")
    return redirect(url_for("apartments.find"))


@bp.post("/search/<int:search_id>/finish")
def search_finish(search_id: int):
    """End a manual run: flats from the sites you used that were not sent again become 'No longer listed'."""
    conn = get_db()
    run = models.open_run(conn, search_id)
    if run:
        res = models.finish_run(conn, run["id"], pages=models.run_pages(conn, run["id"]))
        msg = f"Re-search finished: {res['seen']} seen, {res['new']} new, {res['gone']} no longer listed."
        if res["unchecked"]:
            msg += f" {res['unchecked']} not checked (their results page was not sent this time), still listed."
        flash(msg, "success")
    return redirect(url_for("apartments.index", search=search_id))


@bp.get("/search/status")
def search_status():
    resp = jsonify(runner.snapshot())
    resp.headers["Cache-Control"] = "no-store"
    return resp


@bp.route("/add", methods=["GET", "POST"])
def add():
    if request.method == "POST":
        f = request.form
        text = f.get("text", "")
        title = f.get("title", "").strip() or (text.strip().splitlines() or [""])[0][:120]
        if not title:
            flash("Add a title or paste the ad text.", "error")
            return render_template("apartments/add.html", active=M, accent=ACCENT, f=f, kinds=KINDS, kind_labels=KIND_LABELS)
        ov = {
            "rent": _int(f.get("rent")), "rooms": _float(f.get("rooms")), "size": _int(f.get("size")),
            "furnished": {"yes": True, "no": False}.get(f.get("furnished", "")),
            "lease": {"short": "short", "long": "long"}.get(f.get("lease", ""), ""),
            "kind": f.get("kind") if f.get("kind") in KINDS else "",
            "available": f.get("available") or "",
        }
        conn = get_db()
        apt_id, new = models.save_apartment(conn, title=title, text=text, url=f.get("url", ""),
                                            location=f.get("location", ""), overrides=ov, who=f.get("who", "").strip()[:40],
                                            search_id=current_search(conn)["id"])
        flash("Flat added." if new else "That flat was already here. It was updated.", "success")
        return redirect(url_for("apartments.index", tab="good") + f"#apt-{apt_id}")
    return render_template("apartments/add.html", active=M, accent=ACCENT, f={}, kinds=KINDS, kind_labels=KIND_LABELS)


def _int(v):
    m = re.sub(r"\D", "", v or "")
    return int(m) if m else None


def _float(v):
    try:
        return float((v or "").replace(",", "."))
    except ValueError:
        return None


@bp.post("/<int:apt_id>/status")
def status(apt_id: int):
    value = request.form.get("status") or None
    models.set_status(get_db(), apt_id, None if value == "clear" else value)
    return _back(f"apt-{apt_id}")


@bp.post("/<int:apt_id>/note")
def note(apt_id: int):
    models.set_note(get_db(), apt_id, request.form.get("who", ""), request.form.get("note", ""))
    return _back(f"apt-{apt_id}")


def _back(anchor: str):
    target = (request.referrer or url_for("apartments.index")).split("#")[0]
    return redirect(target + f"#{anchor}")


@bp.route("/filters", methods=["GET", "POST"])
def filters():
    if request.method == "POST":
        f = request.form
        profile = f.get("profile") if f.get("profile") in PROFILES else "season"
        set_setting(M, "profile", profile)
        set_setting(M, "max_rent", _int(f.get("max_rent")) or 0)
        set_setting(M, "income", _int(f.get("income")) or 0)
        set_setting(M, "people", max(1, _int(f.get("people")) or 1))
        start = f.get("start", "").strip()
        set_setting(M, "start", start)
        set_setting(M, "show_hidden", bool(f.get("show_hidden")))
        raw = f.get("targets_raw", "")
        set_setting(M, "targets_raw", raw)
        bad = targets.parse_lines(raw)[1]
        if bad:
            flash("Saved. SVICA does not know these towns yet: " + "; ".join(bad) +
                  ". Use a nearby bigger town, or leave out the distance for these.", "error")
        else:
            flash("Filters saved.", "success")
        return redirect(url_for("apartments.index"))
    from modules.jobs.regions import towns
    return render_template("apartments/filters.html", active=M, accent=ACCENT, p=prefs(),
                           town_names=sorted(t["name"] for t in towns()))


@bp.route("/with-job")
def with_job():
    rows = targets.jobs_with_housing(get_db())
    return render_template("apartments/with_job.html", active=M, accent=ACCENT, rows=rows)


# ---- Other sites + bookmark ----------------------------------------------------------------------

BOOKMARKLET = r"""(function(){var here=location.href.split('#')[0];var money=/(CHF|SFr\.?|Fr\.)\s*\d|\d[\d'\u2019.,]*\s*(CHF|Fr\.|\.-)/i,room=/(zimmer|rooms?|pi[e\u00e8]ces|\bm2\b|m\u00b2|\bqm\b)/i;var items=[],seen={},cards=[];[].slice.call(document.querySelectorAll('a[href]')).forEach(function(a){var u=a.href.split('#')[0];if(seen[u]||u===here||!/^https?:/.test(u))return;var c=a.closest('article,li,[class*=card],[class*=Card],[class*=listing],[class*=Listing],[class*=result],[class*=Result]');if(!c||c===document.body||cards.indexOf(c)>-1)return;var t=(c.innerText||'').trim();if(t.length<30||t.length>2500||!money.test(t)||!room.test(t))return;cards.push(c);seen[u]=1;var h=c.querySelector('h1,h2,h3,h4');items.push({title:(h?h.innerText:a.innerText||t).trim().split('\n')[0].slice(0,200),text:t,url:u});});var list=items.length>=3;if(!list){var h1=document.querySelector('h1');var m=document.querySelector('main')||document.body;var o=document.querySelector('meta[property="og:title"]');items=[{title:(h1?h1.innerText:(o?o.content:document.title)).trim().slice(0,200),text:m.innerText.slice(0,20000),url:here}];}var complete=items.length<=60;items=items.slice(0,60);var f=document.createElement('form');f.method='POST';f.action='IMPORT_URL';f.target='_blank';var i=document.createElement('input');i.type='hidden';i.name='payload';i.value=JSON.stringify({page:here,list:list,complete:complete,items:items});f.appendChild(i);document.body.appendChild(f);f.submit();f.remove();})();"""


@bp.route("/find")
def find():
    conn = get_db()
    p = prefs()
    search = current_search(conn)
    f = flt.from_dict(search["filters"])
    place = f.town or (targets.manual_targets()[0]["town"] if targets.manual_targets() else "")
    groups: dict[str, list] = {}
    for s in sites.SITES:
        groups.setdefault(s["group"], []).append({**s, "href": sites.site_url(s, place)})
    import_url = request.host_url.rstrip("/") + url_for("apartments.import_ads")
    bookmarklet = "javascript:" + quote(BOOKMARKLET.replace("IMPORT_URL", import_url),
                                        safe="()[]{}=;:,.'!*/?&+-_~$")
    run = models.open_run(conn, search["id"])
    sent = sum(1 for h in models.search_hits(conn, search["id"]).values() if run and h["last_run"] == run["id"])
    return render_template("apartments/find.html", active=M, accent=ACCENT, groups=groups, titles=sites.GROUP_TITLES,
                           bookmarklet=bookmarklet, p=p, place=place, search=search, summary=flt.summary(f),
                           modes=sites.modes(), checked=sites.CHECKED, run=run, run_sent=sent)


def parse_import(payload) -> list[dict]:
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise ValueError("payload must be an object with an 'items' list")
    out = []
    preview = bool(payload.get("list")) and len(payload["items"]) > 1
    for it in payload["items"][:60]:
        if not isinstance(it, dict):
            continue
        url, title = it.get("url"), (it.get("title") or "").strip()
        if not isinstance(url, str) or not re.match(r"https?://", url) or not title:
            continue
        out.append({"url": url, "title": title.splitlines()[0][:200], "text": str(it.get("text") or "")[:20000],
                    "location": str(it.get("location") or ""), "preview": preview})
    if not out:
        raise ValueError("no usable ads in payload")
    return out


@bp.post("/import")
def import_ads():
    raw = request.form.get("payload") if request.form else None
    try:
        payload = json.loads(raw) if raw is not None else request.get_json(force=True, silent=True)
        items = parse_import(payload)
    except (ValueError, TypeError) as exc:
        if raw is not None:
            return render_template("apartments/import_done.html", active=M, accent=ACCENT, error=str(exc), rows=[]), 400
        return jsonify({"error": str(exc)}), 400
    conn = get_db()
    search = current_search(conn)
    ids, new = [], 0
    page = payload.get("page") if payload.get("list") and payload.get("complete") is True and isinstance(payload.get("page"), str) else None
    if page and not re.match(r"https?://", page):
        page = None
    for it in items:
        apt_id, is_new = models.save_apartment(conn, search_id=search["id"], page=page, **it)
        ids.append(apt_id)
        new += int(is_new)
    if page:
        models.add_run_page(conn, search["id"], page)
    if raw is not None:
        rows = [r for r in scored_rows(conn, None, search)[0] if r["id"] in ids]
        return render_template("apartments/import_done.html", active=M, accent=ACCENT, rows=rows, new=new, error=None,
                               status_labels=STATUS_LABELS, search=search, skipped=len(ids) - len(rows),
                               run=models.open_run(conn, search["id"])), 201
    return jsonify({"imported": len(items), "new": new}), 201


@bp.app_template_filter("chf")
def _chf(v) -> str:
    return f"CHF {int(v):,}".replace(",", "’") if v is not None else ""


@bp.app_template_filter("free_from")
def _free_from(v) -> str:
    if not v:
        return ""
    if v == "now":
        return "Free now"
    try:
        from datetime import date
        d = date.fromisoformat(v)
        return f"Free from {d.day} {d.strftime('%b %Y')}"
    except ValueError:
        return ""
