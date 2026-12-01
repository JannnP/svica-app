"""Stored flats and rooms. Facts are stored as read from the ad; the score is worked out when the page is shown,
because it depends on the viewer's settings and the chosen target (a job town), which change often."""
from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import datetime
from urllib.parse import urlparse, urlunparse

from modules.apartments.facts import Facts, extract
from modules.jobs.regions import resolve_place

STATUSES = ("saved", "contacted", "viewing", "applied", "not_for_me")
IN_PROGRESS = ("contacted", "viewing", "applied")


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS apartments (
            id INTEGER PRIMARY KEY,
            source TEXT NOT NULL,
            source_id TEXT NOT NULL,
            url TEXT,
            title TEXT NOT NULL,
            location TEXT, canton TEXT, lat REAL, lon REAL,
            kind TEXT NOT NULL DEFAULT 'flat',
            rent INTEGER, rent_kind TEXT NOT NULL DEFAULT '',
            rooms REAL, size INTEGER,
            furnished INTEGER,            -- NULL = not stated
            utilities_incl INTEGER,       -- NULL = not stated
            lease TEXT NOT NULL DEFAULT '',
            min_months INTEGER,
            available TEXT,
            deposit_months REAL, deposit_chf INTEGER,
            flags TEXT NOT NULL DEFAULT '[]',
            scam TEXT NOT NULL DEFAULT '[]',
            text TEXT NOT NULL DEFAULT '',
            status TEXT,
            who TEXT NOT NULL DEFAULT '',
            note TEXT NOT NULL DEFAULT '',
            is_new INTEGER NOT NULL DEFAULT 1,
            first_seen TEXT NOT NULL,
            last_seen TEXT NOT NULL,
            UNIQUE (source, source_id)
        );
        """
    )
    conn.commit()


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def normalise_url(url: str) -> str:
    u = urlparse(url.strip())
    return urlunparse((u.scheme, u.netloc.lower(), u.path.rstrip("/"), "", "", ""))


def source_for(url: str) -> str:
    host = urlparse(url).netloc.lower().removeprefix("www.")
    return host.rsplit(".", 1)[0] if host else "manual"


def _tri(v):
    return None if v is None else int(bool(v))


def save_apartment(conn: sqlite3.Connection, *, title: str, text: str = "", url: str = "", location: str = "",
                   overrides: dict | None = None, who: str = "") -> tuple[int, bool]:
    """Read the ad, store it. Facts typed in by the user (overrides) win over facts read from the text.
    Returns (id, is_new). Re-sending the same ad updates it but keeps its status, who and note."""
    f: Facts = extract(title, text)
    ov = {k: v for k, v in (overrides or {}).items() if v not in (None, "")}
    for k, v in ov.items():
        setattr(f, k, v)
    place, canton, lat, lon = resolve_place(location) if location else (None, None, None, None)
    if not place:
        place, canton, lat, lon = resolve_place(title)
    if not place:
        place, canton, lat, lon = resolve_place(text[:1500])
    loc = location.strip() or (place or "")
    url = normalise_url(url) if url else ""
    key = url or f"{title}|{loc}|{f.rent}"
    source = source_for(url) if url else "manual"
    sid = hashlib.sha1(key.encode()).hexdigest()[:16]
    now = _now()
    existed = conn.execute("SELECT 1 FROM apartments WHERE source=? AND source_id=?", (source, sid)).fetchone() is not None
    conn.execute(
        """
        INSERT INTO apartments (source, source_id, url, title, location, canton, lat, lon, kind, rent, rent_kind, rooms,
                                size, furnished, utilities_incl, lease, min_months, available, deposit_months,
                                deposit_chf, flags, scam, text, who, is_new, first_seen, last_seen)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?)
        ON CONFLICT (source, source_id) DO UPDATE SET
            url=excluded.url, title=excluded.title, location=excluded.location, canton=excluded.canton,
            lat=excluded.lat, lon=excluded.lon, kind=excluded.kind, rent=excluded.rent, rent_kind=excluded.rent_kind,
            rooms=excluded.rooms, size=excluded.size, furnished=excluded.furnished,
            utilities_incl=excluded.utilities_incl, lease=excluded.lease, min_months=excluded.min_months,
            available=excluded.available, deposit_months=excluded.deposit_months, deposit_chf=excluded.deposit_chf,
            flags=excluded.flags, scam=excluded.scam, text=excluded.text, last_seen=excluded.last_seen
        """,
        (source, sid, url, title[:200], loc, canton, lat, lon, f.kind, f.rent, f.rent_kind, f.rooms, f.size,
         _tri(f.furnished), _tri(f.utilities_incl), f.lease, f.min_months, f.available, f.deposit_months,
         f.deposit_chf, json.dumps(f.flags), json.dumps(f.scam, ensure_ascii=False), text[:20000], who, now, now),
    )
    conn.commit()
    row = conn.execute("SELECT id FROM apartments WHERE source=? AND source_id=?", (source, sid)).fetchone()
    return row["id"], not existed


def _row(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["flags"] = json.loads(d["flags"] or "[]")
    d["scam"] = json.loads(d["scam"] or "[]")
    for k in ("furnished", "utilities_incl"):
        d[k] = None if d[k] is None else bool(d[k])
    d["text_len"] = len(d.get("text") or "") if d.get("source") != "manual" or d.get("text") else None
    return d


def list_apartments(conn: sqlite3.Connection, ids: list[int] | None = None) -> list[dict]:
    sql = "SELECT * FROM apartments"
    args: list = []
    if ids is not None:
        sql += f" WHERE id IN ({','.join('?' * len(ids)) or 'NULL'})"
        args = ids
    return [_row(r) for r in conn.execute(sql + " ORDER BY first_seen DESC, id DESC", args)]


def set_status(conn: sqlite3.Connection, apt_id: int, status: str | None) -> None:
    if status is not None and status not in STATUSES:
        return
    conn.execute("UPDATE apartments SET status=?, is_new=0 WHERE id=?", (status, apt_id))
    conn.commit()


def set_note(conn: sqlite3.Connection, apt_id: int, who: str, note: str) -> None:
    conn.execute("UPDATE apartments SET who=?, note=? WHERE id=?", (who.strip()[:40], note.strip()[:500], apt_id))
    conn.commit()


def mark_seen(conn: sqlite3.Connection) -> None:
    conn.execute("UPDATE apartments SET is_new=0 WHERE is_new=1")
    conn.commit()
