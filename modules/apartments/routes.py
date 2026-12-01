"""Screens for the Apartments area."""
from __future__ import annotations

import json
import re
from urllib.parse import quote

from flask import Blueprint, flash, jsonify, redirect, render_template, request, url_for

from core.db import get_db
from core.settings import get_setting, set_setting
from modules.apartments import models, sites, targets
from modules.apartments.facts import KINDS
from modules.apartments.scoring import PROFILES, Settings, assess
from modules.jobs.regions import CANTONS, town_by_name

bp = Blueprint("apartments", __name__, template_folder="templates")
ACCENT = "#16a34a"
M = "apartments"
TABS = [("good", "Good match"), ("possible", "Possible"), ("hidden", "Hidden"), ("saved", "Saved"), ("progress", "In progress")]
STATUS_LABELS = {"saved": "Saved", "contacted": "Contacted", "viewing": "Viewing", "applied": "Applied", "not_for_me": "Not for me"}
KIND_LABELS = {"flat": "Flat", "studio": "Studio", "room": "Room", "shared": "Shared flat", "other": "Not a home"}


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


def _settings(p: dict) -> Settings:
    return Settings(profile=p["profile"], max_rent=int(p["max_rent"] or 0), income=int(p["income"] or 0),
                    people=max(1, int(p["people"] or 1)), start=p["start"] or "")


def _chosen(all_t: list[dict], key: str | None) -> list[dict]:
    """The target picked in the page, or all of them (a flat is then measured to the nearest)."""
    if key:
        one = [t for t in all_t if t["id"] == key]
        if one:
            return one
    return all_t


def scored_rows(conn, key: str | None = None):
    p = prefs()
    s = _settings(p)
    all_t = targets.all_targets(conn)
    use = _chosen(all_t, key)
    rows = models.list_apartments(conn)
    for r in rows:
        res = assess(r, s, use)
        r["res"] = res
        r["kind_label"] = KIND_LABELS.get(r["kind"], "Flat")
        # what speaks against first, then the rest; the distance is already on its own line
        ordered = sorted(res.reasons, key=lambda x: (x.group == "distance", {"problem": 0, "cap": 1}.get(x.effect, 2)))
        r["top"], r["more"] = ordered[:3], ordered[3:]
        r["site"] = sites.name_for(r["source"])
    order = {"good": 0, "likely": 1, "maybe": 2, "long_shot": 3, "": 4}
    # best fit first; among equal scores the cheaper one (per person) comes first
    rows.sort(key=lambda r: (order.get(r["res"].tier, 4), -r["res"].score, r["res"].per_person or 10**6, -r["id"]))
    return rows, all_t, p


def _tab_rows(rows, tab: str):
    if tab in ("good", "possible", "hidden"):
        return [r for r in rows if r["res"].bucket == tab and r["status"] != "not_for_me"]
    if tab == "saved":
        return [r for r in rows if r["status"] == "saved"]
    return [r for r in rows if r["status"] in models.IN_PROGRESS]


@bp.route("/")
def index():
    conn = get_db()
    key = request.args.get("target") or None
    tab = request.args.get("tab", "good")
    rows, all_t, p = scored_rows(conn, key)
    counts = {t: len(_tab_rows(rows, t)) for t, _ in TABS}
    if tab == "good" and not counts["good"] and counts["possible"]:
        tab = "possible"
    shown = _tab_rows(rows, tab)
    if tab == "hidden" and not p["show_hidden"]:
        shown = []
    housing = len(targets.jobs_with_housing(conn, 200))
    return render_template("apartments/index.html", active=M, accent=ACCENT, rows=shown, tab=tab, tabs=TABS,
                           counts=counts, p=p, targets=all_t, target_key=key, housing=housing,
                           status_labels=STATUS_LABELS)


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
        apt_id, new = models.save_apartment(get_db(), title=title, text=text, url=f.get("url", ""),
                                            location=f.get("location", ""), overrides=ov, who=f.get("who", "").strip()[:40])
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

BOOKMARKLET = r"""(function(){var h=document.querySelector('h1');var m=document.querySelector('main')||document.body;var o=document.querySelector('meta[property="og:title"]');var f=document.createElement('form');f.method='POST';f.action='IMPORT_URL';f.target='_blank';var i=document.createElement('input');i.type='hidden';i.name='payload';i.value=JSON.stringify({page:location.href,items:[{title:(h?h.innerText:(o?o.content:document.title)).trim().slice(0,200),text:m.innerText.slice(0,20000),url:location.href.split('#')[0]}]});f.appendChild(i);document.body.appendChild(f);f.submit();f.remove();})();"""


@bp.route("/find")
def find():
    p = prefs()
    all_t = targets.manual_targets()
    place = all_t[0]["town"] if all_t else ""
    groups: dict[str, list] = {}
    for s in sites.SITES:
        groups.setdefault(s["group"], []).append({**s, "href": sites.site_url(s, place)})
    import_url = request.host_url.rstrip("/") + url_for("apartments.import_ads")
    bookmarklet = "javascript:" + quote(BOOKMARKLET.replace("IMPORT_URL", import_url),
                                        safe="()[]{}=;:,.'!*/?&+-_~$")
    return render_template("apartments/find.html", active=M, accent=ACCENT, groups=groups, titles=sites.GROUP_TITLES,
                           bookmarklet=bookmarklet, p=p, place=place)


def parse_import(payload) -> list[dict]:
    if not isinstance(payload, dict) or not isinstance(payload.get("items"), list):
        raise ValueError("payload must be an object with an 'items' list")
    out = []
    for it in payload["items"][:20]:
        if not isinstance(it, dict):
            continue
        url, title = it.get("url"), (it.get("title") or "").strip()
        if not isinstance(url, str) or not re.match(r"https?://", url) or not title:
            continue
        out.append({"url": url, "title": title.splitlines()[0][:200], "text": str(it.get("text") or "")[:20000],
                    "location": str(it.get("location") or "")})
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
    ids, new = [], 0
    for it in items:
        apt_id, is_new = models.save_apartment(conn, **it)
        ids.append(apt_id)
        new += int(is_new)
    if raw is not None:
        rows, _, _ = scored_rows(conn)
        rows = [r for r in rows if r["id"] in ids]
        return render_template("apartments/import_done.html", active=M, accent=ACCENT, rows=rows, new=new, error=None,
                               status_labels=STATUS_LABELS), 201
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
