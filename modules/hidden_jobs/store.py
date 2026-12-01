"""Employers to watch, career-page checks and speculative applications."""
from __future__ import annotations

import json
import re
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "employers.json"
FOLLOW_UP_DAYS = 10
OTHER_LANG_REGIONS = {"fr", "it"}  # shown only with "Include French-speaking regions" on


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS hj_employers (
            id TEXT PRIMARY KEY, name TEXT NOT NULL, industry TEXT NOT NULL,
            town TEXT, canton TEXT, lang_region TEXT, careers_url TEXT, note TEXT,
            social TEXT NOT NULL DEFAULT '{}', social_checked_on TEXT,
            origin TEXT NOT NULL DEFAULT 'list', added_on TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS hj_checks (
            employer_id TEXT PRIMARY KEY REFERENCES hj_employers(id) ON DELETE CASCADE,
            checked_at TEXT NOT NULL, ok INTEGER NOT NULL, http_status INTEGER,
            text_hash TEXT, changed INTEGER NOT NULL DEFAULT 0, error TEXT
        );
        CREATE TABLE IF NOT EXISTS hj_applications (
            id INTEGER PRIMARY KEY, employer_id TEXT NOT NULL REFERENCES hj_employers(id) ON DELETE CASCADE,
            contact TEXT, sent_on TEXT NOT NULL, follow_up_on TEXT NOT NULL,
            reply TEXT, notes TEXT
        );
        """
    )
    cols = {r["name"] for r in conn.execute("PRAGMA table_info(hj_checks)")}
    for col, ddl in (("baseline", "INTEGER NOT NULL DEFAULT 0"), ("since", "TEXT"), ("changes", "INTEGER NOT NULL DEFAULT 0")):   # added later: older databases get them here
        if col not in cols:
            conn.execute(f"ALTER TABLE hj_checks ADD COLUMN {col} {ddl}")
    conn.execute("UPDATE hj_checks SET since = checked_at WHERE since IS NULL AND text_hash IS NOT NULL")
    conn.commit()
    seed_from_file(conn)


def seed_from_file(conn: sqlite3.Connection, path: Path = DATA) -> None:
    """Add or refresh employers from employers.json. Employers you added yourself are left alone."""
    today = date.today().isoformat()
    for e in json.loads(path.read_text(encoding="utf-8"))["employers"]:
        conn.execute(
            """INSERT INTO hj_employers (id, name, industry, town, canton, lang_region, careers_url, note, origin, added_on)
               VALUES (?,?,?,?,?,?,?,?, 'list', ?)
               ON CONFLICT(id) DO UPDATE SET name=excluded.name, industry=excluded.industry, town=excluded.town,
                 canton=excluded.canton, lang_region=excluded.lang_region, careers_url=excluded.careers_url,
                 note=excluded.note""",
            (e["id"], e["name"], e["industry"], e.get("town"), e.get("canton"), e.get("lang_region"),
             e.get("careers_url"), e.get("note"), today),
        )
    conn.commit()


def list_employers(conn: sqlite3.Connection, industry: str | None, include_other_regions: bool) -> list[dict]:
    sql = """SELECT e.*, c.checked_at, c.ok, c.http_status, c.changed, c.error, c.baseline, c.since, c.changes
             FROM hj_employers e LEFT JOIN hj_checks c ON c.employer_id = e.id WHERE 1=1"""
    args: list = []
    if industry:
        sql += " AND e.industry = ?"
        args.append(industry)
    sql += " ORDER BY c.changed DESC, e.lang_region IN ('fr','it'), e.name"
    rows = []
    for r in conn.execute(sql, args).fetchall():
        d = dict(r)
        if not include_other_regions and d["lang_region"] in OTHER_LANG_REGIONS:
            continue
        d["social"] = json.loads(d["social"] or "{}")
        d["check"] = check_status(d)
        rows.append(d)
    return rows


def slug(name: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:60] or "employer"


def add_employer(conn: sqlite3.Connection, name: str, industry: str, town: str = "", canton: str = "",
                 lang_region: str = "", careers_url: str = "", note: str = "", origin: str = "you") -> str:
    eid = slug(name)
    conn.execute(
        """INSERT OR IGNORE INTO hj_employers (id, name, industry, town, canton, lang_region, careers_url, note, origin, added_on)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (eid, name, industry, town, canton, lang_region, careers_url, note, origin, date.today().isoformat()),
    )
    conn.commit()
    return eid


def set_social(conn: sqlite3.Connection, employer_id: str, label: str, url: str) -> None:
    row = conn.execute("SELECT social FROM hj_employers WHERE id=?", (employer_id,)).fetchone()
    social = json.loads(row["social"] or "{}") if row else {}
    if url:
        social[label] = url
    else:
        social.pop(label, None)
    conn.execute("UPDATE hj_employers SET social=? WHERE id=?", (json.dumps(social), employer_id))
    conn.commit()


def mark_social_checked(conn: sqlite3.Connection, employer_id: str) -> None:
    conn.execute("UPDATE hj_employers SET social_checked_on=? WHERE id=?", (date.today().isoformat(), employer_id))
    conn.commit()


def _short(iso: str) -> str:
    d = datetime.fromisoformat(iso)
    return f"{d.day} {d:%b}"


def check_status(e: dict) -> dict:
    """What the last career-page check says about one employer: {"kind", "text"}.
    kinds: changed, broken, baseline (first check, nothing to compare yet), same, never, manual, none."""
    from modules.hidden_jobs.checker import is_manual_only   # imported here: checker imports this module

    if not e.get("careers_url"):
        return {"kind": "none", "text": ""}
    if is_manual_only(e["careers_url"]):
        return {"kind": "manual", "text": "Not checked automatically (the site does not allow it). Open it by hand."}
    if not e.get("checked_at"):
        return {"kind": "never", "text": "Not checked yet"}
    if not e["ok"]:
        return {"kind": "broken", "text": f"Did not open ({e.get('error') or 'no answer'}). Open it by hand."}
    since = _short(e["since"]) if e.get("since") else _short(e["checked_at"])
    if e["changed"]:
        return {"kind": "changed", "text": f"Changed on {since}. Look at the page."}
    if e.get("baseline"):
        return {"kind": "baseline", "text": f"Starting point saved {since}. Changes show from the next check."}
    return {"kind": "same", "text": f"No change since {since} (checked {_short(e['checked_at'])})"}


def record_check(conn: sqlite3.Connection, employer_id: str, ok: bool, http_status: int | None,
                 text_hash: str | None, error: str | None) -> str:
    """Store a career-page check. Returns what happened: "baseline" (first good check, nothing to compare),
    "changed", "unchanged" or "broken". A change stays flagged until "Seen it"."""
    prev = conn.execute("SELECT text_hash, changed, baseline, since, changes FROM hj_checks WHERE employer_id=?", (employer_id,)).fetchone()
    now = datetime.now().isoformat(timespec="seconds")
    if not (ok and text_hash):
        outcome, changed, baseline, since = "broken", bool(prev and prev["changed"]), bool(prev and prev["baseline"]), prev["since"] if prev else None
    elif not prev or not prev["text_hash"]:
        outcome, changed, baseline, since = "baseline", False, True, now
    elif prev["text_hash"] != text_hash:
        outcome, changed, baseline, since = "changed", True, False, now
    else:
        outcome, changed, baseline, since = "unchanged", bool(prev["changed"]), False, prev["since"] or now
    changes = (prev["changes"] if prev else 0) + (outcome == "changed")   # changes since you last pressed "Seen it"
    conn.execute(
        """INSERT INTO hj_checks (employer_id, checked_at, ok, http_status, text_hash, changed, error, baseline, since, changes)
           VALUES (?,?,?,?,?,?,?,?,?,?)
           ON CONFLICT(employer_id) DO UPDATE SET checked_at=excluded.checked_at, ok=excluded.ok,
             http_status=excluded.http_status, error=excluded.error, changed=excluded.changed,
             baseline=excluded.baseline, since=excluded.since, changes=excluded.changes,
             text_hash=COALESCE(excluded.text_hash, hj_checks.text_hash)""",
        (employer_id, now, int(ok), http_status, text_hash, int(changed), error, int(baseline), since, changes),
    )
    conn.commit()
    return outcome


def clear_changed(conn: sqlite3.Connection, employer_id: str) -> None:
    conn.execute("UPDATE hj_checks SET changed=0, changes=0 WHERE employer_id=?", (employer_id,))
    conn.commit()


def add_application(conn: sqlite3.Connection, employer_id: str, contact: str, sent_on: date, notes: str = "") -> int:
    follow = sent_on + timedelta(days=FOLLOW_UP_DAYS)
    cur = conn.execute(
        "INSERT INTO hj_applications (employer_id, contact, sent_on, follow_up_on, notes) VALUES (?,?,?,?,?)",
        (employer_id, contact, sent_on.isoformat(), follow.isoformat(), notes),
    )
    conn.commit()
    return cur.lastrowid


def set_reply(conn: sqlite3.Connection, app_id: int, reply: str) -> None:
    conn.execute("UPDATE hj_applications SET reply=? WHERE id=?", (reply, app_id))
    conn.commit()


def list_applications(conn: sqlite3.Connection, today: date | None = None) -> list[dict]:
    today = today or date.today()
    rows = []
    for r in conn.execute(
        """SELECT a.*, e.name AS employer FROM hj_applications a JOIN hj_employers e ON e.id = a.employer_id
           ORDER BY a.reply IS NOT NULL, a.follow_up_on"""
    ).fetchall():
        d = dict(r)
        d["follow_up_due"] = not d["reply"] and d["follow_up_on"] <= today.isoformat()
        rows.append(d)
    return rows


def suggested_employers(conn: sqlite3.Connection, limit: int = 15) -> list[dict]:
    """Companies whose ads were a Good match on job sites but are not on the watch list yet."""
    try:
        rows = conn.execute(
            """SELECT company, MIN(location) AS location, MIN(canton) AS canton, COUNT(*) AS n
               FROM listings WHERE bucket = 'good' AND company IS NOT NULL AND company != ''
               GROUP BY company ORDER BY n DESC LIMIT 100"""
        ).fetchall()
    except sqlite3.OperationalError:  # jobs module not installed
        return []
    known = {r["name"].lower() for r in conn.execute("SELECT name FROM hj_employers")}
    known_ids = {r["id"] for r in conn.execute("SELECT id FROM hj_employers")}
    out = [dict(r) for r in rows if r["company"].lower() not in known and slug(r["company"]) not in known_ids]
    return out[:limit]
