"""Screens for the Hidden jobs area (watchmaking and hotels)."""
from __future__ import annotations

from datetime import date

from flask import Blueprint, flash, redirect, render_template, request, url_for

from core.db import get_db
from core.settings import get_setting, set_setting
from modules.hidden_jobs import store
from modules.hidden_jobs.checker import check_careers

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
    {"name": "Summer season (June to September)", "hiring": "February to April", "months": [2, 3, 4]},
    {"name": "Winter season (December to April)", "hiring": "August to October", "months": [8, 9, 10]},
]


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
    ctx = dict(active=M, accent=ACCENT, tab=tab, tabs=TABS, industries=INDUSTRIES, include_french=include_other())
    if tab in INDUSTRY_IDS:
        ctx["employers"] = store.list_employers(conn, tab, include_other())
        hidden_count = len(store.list_employers(conn, tab, True)) - len(ctx["employers"])
        ctx["hidden_count"] = hidden_count
        ctx["suggested"] = store.suggested_employers(conn) if tab == "hotel" else []
    elif tab == "applications":
        ctx["groups"] = _application_groups(store.list_applications(conn), date.today())
        ctx["employers"] = sorted(store.list_employers(conn, None, True), key=lambda e: e["name"].lower())
        ctx["letter"] = get_setting(M, "letter", DEFAULT_LETTER)
        ctx["today"] = date.today().isoformat()
    else:
        month = date.today().month
        ctx["seasons"] = [dict(s, now=month in s["months"]) for s in SEASONS]
    return render_template("hidden_jobs/index.html", **ctx)


@bp.post("/settings")
def settings():
    set_setting(M, "include_french", bool(request.form.get("include_french")))
    return redirect(request.referrer or url_for("hidden_jobs.index"))


@bp.post("/check")
def check():
    conn = get_db()
    tab = request.form.get("tab") or None
    employers = store.list_employers(conn, tab if tab in INDUSTRY_IDS else None, include_other())
    res = check_careers(conn, employers)
    msg = f"Checked {res['checked']} career pages."
    if res["changed"]:
        msg += f" Changed since last time: {', '.join(res['changed'])}."
    if res["broken"]:
        msg += f" Could not open: {', '.join(res['broken'])}."
    flash(msg, "error" if res["broken"] else "info")
    return redirect(url_for("hidden_jobs.index", tab=tab or "watch"))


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
