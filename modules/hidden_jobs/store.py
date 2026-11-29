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
    sql = """SELECT e.*, c.checked_at, c.ok, c.http_status, c.changed, c.error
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


def record_check(conn: sqlite3.Connection, employer_id: str, ok: bool, http_status: int | None,
                 text_hash: str | None, error: str | None) -> bool:
    """Store a career-page check. Returns True when the page changed since the last good check."""
    prev = conn.execute("SELECT text_hash FROM hj_checks WHERE employer_id=?", (employer_id,)).fetchone()
    changed = bool(ok and prev and prev["text_hash"] and text_hash and prev["text_hash"] != text_hash)
    conn.execute(
        """INSERT INTO hj_checks (employer_id, checked_at, ok, http_status, text_hash, changed, error)
           VALUES (?,?,?,?,?,?,?)
           ON CONFLICT(employer_id) DO UPDATE SET checked_at=excluded.checked_at, ok=excluded.ok,
             http_status=excluded.http_status, error=excluded.error, changed=excluded.changed,
             text_hash=COALESCE(excluded.text_hash, hj_checks.text_hash)""",
        (employer_id, datetime.now().isoformat(timespec="seconds"), int(ok), http_status, text_hash, int(changed), error),
    )
    conn.commit()
    return changed


def clear_changed(conn: sqlite3.Connection, employer_id: str) -> None:
    conn.execute("UPDATE hj_checks SET changed=0 WHERE employer_id=?", (employer_id,))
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
