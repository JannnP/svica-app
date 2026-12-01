"""Screens for the Hidden jobs area (watchmaking and hotels)."""
from __future__ import annotations

from datetime import date

from flask import Blueprint, current_app, flash, jsonify, redirect, render_template, request, url_for

from core import island
from core.db import get_db
from core.settings import get_setting, set_setting
from modules.hidden_jobs import bg_check, store
from modules.hidden_jobs.checker import checkable

bp = Blueprint("hidden_jobs", __name__, template_folder="templates")
ACCENT = "#d97706"
M = "hidden_jobs"
INDUSTRIES = [("watch", "Watchmaking"), ("hotel", "Hotels"), ("resort", "Resorts & lifts"),
              ("logistics", "Logistics & factories"), ("farm", "Farms"), ("cleaning", "Cleaning"), ("agency", "Agencies")]
INDUSTRY_IDS = tuple(i for i, _ in INDUSTRIES)
TABS = INDUSTRIES + [("applications", "Applications"), ("season", "Season calendar")]
DEFAULT_LETTER = """Dear Hiring Team,

I am an EU citizen from Slovenia, free to work in Switzerland, and I would like to join {employer}.
I am reliable, learn quickly and am happy to start in an entry-level role such as {role}.
I speak English{german}. I can start {start}.

I have attached my CV and would be glad to come for a trial day.

Kind regards,
[Your name]
[Phone] · [Email]"""

SEASONS = [
    {"name": "Summer season", "work": "June to September", "work_months": [6, 7, 8, 9],
     "hiring": "February to April", "months": [2, 3, 4]},
    {"name": "Winter season", "work": "December to April", "work_months": [12, 1, 2, 3, 4],
     "hiring": "August to October", "months": [8, 9, 10]},
]
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]


def season_view(today: date) -> list[dict]:
    """Seasons sorted by how soon their hiring window opens; the open one first."""
    out = []
    for s in SEASONS:
        now = today.month in s["months"]
        wait = 0 if now else (s["months"][0] - today.month) % 12
        out.append(dict(s, now=now, wait=wait, starts=s["hiring"].split(" to ")[0]))
    return sorted(out, key=lambda s: s["wait"])


def watch_summary(employers: list[dict]) -> dict:
    checked = [e["checked_at"] for e in employers if e["checked_at"]]
    kinds = [e["check"]["kind"] for e in employers]
    return {
        "changed": kinds.count("changed"),
        "broken": kinds.count("broken"),
        "baseline": kinds.count("baseline"),
        "last": max(checked)[:10] if checked else None,
        "checkable": len(checkable(employers)),
    }


def _short_date(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d:%b}"


def _application_groups(apps: list[dict], today: date) -> list[dict]:
    """Split applications into what needs doing now, what is waiting, and what got an answer."""
    groups = {k: [] for k in ("due", "waiting", "replied")}
    for a in apps:
        sent, follow = date.fromisoformat(a["sent_on"]), date.fromisoformat(a["follow_up_on"])
        a["sent_short"], a["follow_short"] = _short_date(a["sent_on"]), _short_date(a["follow_up_on"])
        a["days_since"] = (today - sent).days
        a["follow_in"] = (follow - today).days
        a["is_email"] = "@" in (a.get("contact") or "")
        groups["replied" if a["reply"] else "due" if a["follow_up_due"] else "waiting"].append(a)
    return [
        {"key": "due", "title": "Follow up now", "items": groups["due"]},
        {"key": "waiting", "title": "Waiting for a reply", "items": groups["waiting"]},
        {"key": "replied", "title": "Replied", "items": groups["replied"]},
    ]


def include_other() -> bool:
    return bool(get_setting(M, "include_french", False))


@bp.route("/")
def index():
    conn = get_db()
    tab = request.args.get("tab", "watch")
    ctx = dict(check_total=len(checkable(store.list_employers(conn, None, True))), active=M, accent=ACCENT, tab=tab, tabs=TABS, industries=INDUSTRIES, include_french=include_other())
    if tab in INDUSTRY_IDS:
        ctx["employers"] = store.list_employers(conn, tab, include_other())
        hidden_count = len(store.list_employers(conn, tab, True)) - len(ctx["employers"])
        ctx["hidden_count"] = hidden_count
        ctx["summary"] = watch_summary(ctx["employers"])
        ctx["suggested"] = store.suggested_employers(conn) if tab == "hotel" else []
    elif tab == "applications":
        ctx["groups"] = _application_groups(store.list_applications(conn), date.today())
        ctx["employers"] = sorted(store.list_employers(conn, None, True), key=lambda e: e["name"].lower())
        ctx["letter"] = get_setting(M, "letter", DEFAULT_LETTER)
        ctx["today"] = date.today().isoformat()
    else:
        ctx["seasons"] = season_view(date.today())
        ctx["months"] = MONTHS
        ctx["this_month"] = date.today().month
    return render_template("hidden_jobs/index.html", **ctx)


@bp.post("/settings")
def settings():
    set_setting(M, "include_french", bool(request.form.get("include_french")))
    return redirect(request.referrer or url_for("hidden_jobs.index"))


island.register("careers", bg_check.snapshot, bg_check.dismiss)


@bp.post("/check")
def check():
    """Start the career-page check in the background. The island shows progress on every page."""
    tab = request.form.get("tab")
    employers = store.list_employers(get_db(), None, True)   # every employer, all groups, in one run
    page_url = url_for("hidden_jobs.index", tab=tab if tab in INDUSTRY_IDS else "watch")
    busy = island.running_kind()
    started = busy is None and bg_check.start(current_app.config["DB_PATH"], employers, page_url)
    if request.headers.get("X-Requested-With") == "fetch":
        return jsonify({"started": started, **island.snapshot()}), 202 if started else 200
    flash("Check started. Progress is shown at the top." if started else
          "A career-page check is already running." if busy == "careers" else "Wait until the scan is done.", "info")
    return redirect(page_url)


@bp.post("/employers/add")
def add_employer():
    f = request.form
    name = (f.get("name") or "").strip()
    if not name:
        flash("Give the employer a name.", "error")
    else:
        store.add_employer(get_db(), name, f.get("industry") or "hotel", f.get("town", "").strip(),
                           f.get("canton", "").strip().upper(), f.get("lang_region", ""), f.get("careers_url", "").strip(),
                           f.get("note", "").strip(), origin=f.get("origin") or "you")
        flash(f"Added {name} to the watch list.", "info")
    return redirect(request.referrer or url_for("hidden_jobs.index"))


@bp.post("/employers/<employer_id>/social")
def social(employer_id: str):
    conn = get_db()
    f = request.form
    if f.get("checked"):
        store.mark_social_checked(conn, employer_id)
    else:
        store.set_social(conn, employer_id, f.get("label", "Link"), f.get("url", "").strip())
    return redirect(request.referrer or url_for("hidden_jobs.index"))


@bp.post("/employers/<employer_id>/seen")
def seen(employer_id: str):
    store.clear_changed(get_db(), employer_id)
    return redirect(request.referrer or url_for("hidden_jobs.index"))


@bp.post("/applications/add")
def add_application():
    f = request.form
    try:
        sent = date.fromisoformat(f.get("sent_on") or date.today().isoformat())
    except ValueError:
        sent = date.today()
    store.add_application(get_db(), f["employer_id"], f.get("contact", "").strip(), sent, f.get("notes", "").strip())
    flash("Application saved. You'll see a follow-up reminder in 10 days.", "info")
    return redirect(url_for("hidden_jobs.index", tab="applications"))


@bp.post("/applications/<int:app_id>/reply")
def reply(app_id: int):
    store.set_reply(get_db(), app_id, request.form.get("reply", "").strip() or "No")
    return redirect(url_for("hidden_jobs.index", tab="applications"))


@bp.post("/letter")
def letter():
    set_setting(M, "letter", request.form.get("letter") or DEFAULT_LETTER)
    flash("Letter template saved.", "info")
    return redirect(url_for("hidden_jobs.index", tab="applications"))
