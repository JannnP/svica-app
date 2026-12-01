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
        CREATE TABLE IF NOT EXISTS apartment_searches (
            id INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            filters TEXT NOT NULL DEFAULT '{}',
            created TEXT NOT NULL,
            last_run_at TEXT
        );
        CREATE TABLE IF NOT EXISTS apartment_runs (
            id INTEGER PRIMARY KEY,
            search_id INTEGER NOT NULL REFERENCES apartment_searches(id) ON DELETE CASCADE,
            started TEXT NOT NULL,
            finished TEXT,
            status TEXT NOT NULL DEFAULT 'open',      -- open | done | error
            mode TEXT NOT NULL DEFAULT 'manual',      -- manual (you send the ads) | auto
            sources TEXT NOT NULL DEFAULT '[]',       -- JSON: [{"id","name","status","count","new","error"}]
            seen INTEGER NOT NULL DEFAULT 0,
            new INTEGER NOT NULL DEFAULT 0,
            gone INTEGER NOT NULL DEFAULT 0,
            error TEXT
        );
        CREATE TABLE IF NOT EXISTS apartment_hits (
            search_id INTEGER NOT NULL REFERENCES apartment_searches(id) ON DELETE CASCADE,
            apartment_id INTEGER NOT NULL REFERENCES apartments(id) ON DELETE CASCADE,
            first_run INTEGER,
            last_run INTEGER,
            first_seen TEXT NOT NULL,
            gone_at TEXT,                              -- set when a finished run did not see it again; never deleted
            page TEXT,                                 -- the results page it was last seen on (manual runs judge by page)
            PRIMARY KEY (search_id, apartment_id)
        );
        CREATE TABLE IF NOT EXISTS apartment_run_pages (
            run_id INTEGER NOT NULL REFERENCES apartment_runs(id) ON DELETE CASCADE,
            page TEXT NOT NULL,
            PRIMARY KEY (run_id, page)
        );
        """
    )
    # columns added after the first version: old databases get them here
    have = {r[1] for r in conn.execute("PRAGMA table_info(apartments)")}
    for col, decl in (("beds", "INTEGER"), ("pets", "INTEGER"), ("parking", "INTEGER"), ("balcony", "INTEGER"),
                      ("washer", "INTEGER"), ("lift", "INTEGER"), ("transit_min", "INTEGER"),
                      ("preview", "INTEGER NOT NULL DEFAULT 0")):
        if col not in have:
            conn.execute(f"ALTER TABLE apartments ADD COLUMN {col} {decl}")
    for table, col, decl in (("apartment_hits", "page", "TEXT"), ("apartment_runs", "unchecked", "INTEGER NOT NULL DEFAULT 0")):
        if col not in {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {decl}")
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
                   overrides: dict | None = None, who: str = "", preview: bool = False,
                   search_id: int | None = None, page: str | None = None) -> tuple[int, bool]:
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
                                deposit_chf, flags, scam, text, who, beds, pets, parking, balcony, washer, lift,
                                transit_min, preview, is_new, first_seen, last_seen)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?)
        ON CONFLICT (source, source_id) DO UPDATE SET
            url=excluded.url, title=excluded.title, location=excluded.location, canton=excluded.canton,
            lat=excluded.lat, lon=excluded.lon, kind=excluded.kind, rent=excluded.rent, rent_kind=excluded.rent_kind,
            rooms=excluded.rooms, size=excluded.size, furnished=excluded.furnished,
            utilities_incl=excluded.utilities_incl, lease=excluded.lease, min_months=excluded.min_months,
            available=excluded.available, deposit_months=excluded.deposit_months, deposit_chf=excluded.deposit_chf,
            flags=excluded.flags, scam=excluded.scam, text=excluded.text, last_seen=excluded.last_seen,
            beds=excluded.beds, pets=excluded.pets, parking=excluded.parking, balcony=excluded.balcony,
            washer=excluded.washer, lift=excluded.lift, transit_min=excluded.transit_min,
            preview=CASE WHEN excluded.preview = 0 THEN 0 ELSE apartments.preview END
        """,
        (source, sid, url, title[:200], loc, canton, lat, lon, f.kind, f.rent, f.rent_kind, f.rooms, f.size,
         _tri(f.furnished), _tri(f.utilities_incl), f.lease, f.min_months, f.available, f.deposit_months,
         f.deposit_chf, json.dumps(f.flags), json.dumps(f.scam, ensure_ascii=False), text[:20000], who, f.beds,
         _tri(f.pets), _tri(f.parking), _tri(f.balcony), _tri(f.washer), _tri(f.lift), f.transit_min, int(preview),
         now, now),
    )
    conn.commit()
    row = conn.execute("SELECT id FROM apartments WHERE source=? AND source_id=?", (source, sid)).fetchone()
    if search_id:
        attach(conn, search_id, row["id"], page)
    return row["id"], not existed


def _row(r: sqlite3.Row) -> dict:
    d = dict(r)
    d["flags"] = json.loads(d["flags"] or "[]")
    d["scam"] = json.loads(d["scam"] or "[]")
    for k in ("furnished", "utilities_incl", "pets", "parking", "balcony", "washer", "lift"):
        d[k] = None if d.get(k) is None else bool(d[k])
    # a result-list card is short by nature: "very short ad" must not count against it
    d["text_len"] = None if d.get("preview") or (d.get("source") == "manual" and not d.get("text")) else len(d.get("text") or "")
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


# ---- Saved searches, runs and hits ----------------------------------------------------------------

def create_search(conn: sqlite3.Connection, name: str, filters: dict) -> int:
    """A new saved search. It starts with one finished run so that later runs have something to compare with."""
    cur = conn.execute("INSERT INTO apartment_searches (name, filters, created) VALUES (?,?,?)",
                       (name.strip()[:80] or "Search", json.dumps(filters, ensure_ascii=False), _now()))
    sid = cur.lastrowid
    conn.execute("INSERT INTO apartment_runs (search_id, started, finished, status) VALUES (?,?,?, 'done')",
                 (sid, _now(), _now()))
    conn.commit()
    return sid


def update_search(conn: sqlite3.Connection, search_id: int, name: str, filters: dict) -> None:
    conn.execute("UPDATE apartment_searches SET name=?, filters=? WHERE id=?",
                 (name.strip()[:80] or "Search", json.dumps(filters, ensure_ascii=False), search_id))
    conn.commit()


def delete_search(conn: sqlite3.Connection, search_id: int) -> None:
    """Forgets the search and its run history. The flats themselves stay (they may belong to other searches)."""
    conn.execute("DELETE FROM apartment_searches WHERE id=?", (search_id,))
    conn.commit()


def get_search(conn: sqlite3.Connection, search_id: int | None) -> dict | None:
    if not search_id:
        return None
    r = conn.execute("SELECT * FROM apartment_searches WHERE id=?", (search_id,)).fetchone()
    if not r:
        return None
    d = dict(r)
    d["filters"] = json.loads(d["filters"] or "{}")
    return d


def latest_run(conn: sqlite3.Connection, search_id: int) -> dict | None:
    r = conn.execute("SELECT * FROM apartment_runs WHERE search_id=? ORDER BY id DESC LIMIT 1", (search_id,)).fetchone()
    if not r:
        return None
    d = dict(r)
    d["sources"] = json.loads(d["sources"] or "[]")
    return d


def open_run(conn: sqlite3.Connection, search_id: int) -> dict | None:
    run = latest_run(conn, search_id)
    return run if run and run["status"] == "open" else None


def start_run(conn: sqlite3.Connection, search_id: int, mode: str = "manual") -> int:
    """Begin a re-search. An earlier run that was never finished is closed without marking anything as gone."""
    conn.execute("UPDATE apartment_runs SET status='done', finished=? WHERE search_id=? AND status='open'",
                 (_now(), search_id))
    cur = conn.execute("INSERT INTO apartment_runs (search_id, started, mode, status) VALUES (?,?,?, 'open')",
                       (search_id, _now(), mode))
    conn.commit()
    return cur.lastrowid


def page_key(url: str) -> str:
    """A results page, as one stable text: no #fragment, lower-case host, query parameters sorted."""
    u = urlparse(url.split("#")[0])
    q = "&".join(sorted(u.query.split("&"))) if u.query else ""
    return urlunparse((u.scheme, u.netloc.lower(), u.path, "", q, ""))


def attach(conn: sqlite3.Connection, search_id: int, apt_id: int, page: str | None = None) -> None:
    """A flat belongs to a search. Seen again in the latest run: it is listed again (gone mark removed)."""
    run = latest_run(conn, search_id)
    rid = run["id"] if run else None
    conn.execute(
        """INSERT INTO apartment_hits (search_id, apartment_id, first_run, last_run, first_seen, page)
           VALUES (?,?,?,?,?,?)
           ON CONFLICT (search_id, apartment_id) DO UPDATE SET last_run=excluded.last_run, gone_at=NULL,
                                                              page=COALESCE(excluded.page, page)""",
        (search_id, apt_id, rid, rid, _now(), page_key(page) if page else None))
    conn.commit()


def add_run_page(conn: sqlite3.Connection, search_id: int, page: str) -> None:
    """A results page was sent in the open run: flats last seen on it can now be judged at Finish."""
    run = open_run(conn, search_id)
    if run and page:
        conn.execute("INSERT OR IGNORE INTO apartment_run_pages (run_id, page) VALUES (?,?)", (run["id"], page_key(page)))
        conn.commit()


def run_pages(conn: sqlite3.Connection, run_id: int) -> set[str]:
    return {r[0] for r in conn.execute("SELECT page FROM apartment_run_pages WHERE run_id=?", (run_id,))}


def unchecked_ids(conn: sqlite3.Connection, search_id: int, run_id: int, sources: set[str], pages: set[str]) -> set[int]:
    """Listed flats this run neither saw nor could judge: their page was not sent (or they have no page)."""
    out = set()
    for r in conn.execute("""SELECT h.apartment_id, h.page, a.source FROM apartment_hits h JOIN apartments a ON a.id=h.apartment_id
                             WHERE h.search_id=? AND h.gone_at IS NULL AND COALESCE(h.last_run,0)!=?""", (search_id, run_id)):
        if r["source"] not in sources and r["page"] not in pages:
            out.add(r["apartment_id"])
    return out


def finish_run(conn: sqlite3.Connection, run_id: int, sources: set[str] | None = None, per_source: list[dict] | None = None,
               error: str | None = None, pages: set[str] | None = None) -> dict:
    """End a run. Flats of this search that were listed before but not seen in this run get 'No longer listed' with
    the date. Only flats that were really checked are judged: those of an automatic `sources` that read fine, and
    those last seen on a results page in `pages` (the pages sent in a manual run). Everything else stays listed and is
    counted as "not checked". Nothing is ever deleted."""
    run = conn.execute("SELECT * FROM apartment_runs WHERE id=?", (run_id,)).fetchone()
    if not run:
        return {}
    sid = run["search_id"]
    now = _now()
    gone, unchecked = 0, 0
    sources, pages = set(sources or ()), set(pages or ())
    if not error:
        left = unchecked_ids(conn, sid, run_id, sources, pages)
        todo = [r[0] for r in conn.execute("SELECT apartment_id FROM apartment_hits WHERE search_id=? AND gone_at IS NULL "
                                           "AND COALESCE(last_run,0)!=?", (sid, run_id))]
        for apt_id in todo:
            if apt_id not in left:
                conn.execute("UPDATE apartment_hits SET gone_at=? WHERE search_id=? AND apartment_id=?", (now, sid, apt_id))
                gone += 1
        unchecked = len(left)
    seen = conn.execute("SELECT COUNT(*) FROM apartment_hits WHERE search_id=? AND last_run=?", (sid, run_id)).fetchone()[0]
    new = conn.execute("SELECT COUNT(*) FROM apartment_hits WHERE search_id=? AND first_run=?", (sid, run_id)).fetchone()[0]
    conn.execute("UPDATE apartment_runs SET status=?, finished=?, seen=?, new=?, gone=?, unchecked=?, sources=?, error=? WHERE id=?",
                 ("error" if error else "done", now, seen, new, gone, unchecked,
                  json.dumps(per_source or [], ensure_ascii=False), error, run_id))
    conn.execute("UPDATE apartment_searches SET last_run_at=? WHERE id=?", (now, sid))
    conn.commit()
    return {"seen": seen, "new": new, "gone": gone, "unchecked": unchecked}


def search_hits(conn: sqlite3.Connection, search_id: int) -> dict[int, dict]:
    """apartment id -> {"first_run", "last_run", "gone_at", "first_seen"} for one search."""
    return {r["apartment_id"]: dict(r) for r in
            conn.execute("SELECT * FROM apartment_hits WHERE search_id=?", (search_id,))}


def list_searches(conn: sqlite3.Connection) -> list[dict]:
    """All saved searches, newest activity first, with counts for the 'past searches' popover."""
    out = []
    for r in conn.execute("SELECT * FROM apartment_searches ORDER BY COALESCE(last_run_at, created) DESC, id DESC"):
        d = dict(r)
        d["filters"] = json.loads(d["filters"] or "{}")
        run = latest_run(conn, d["id"])
        d["run"] = run
        d["total"] = conn.execute("SELECT COUNT(*) FROM apartment_hits WHERE search_id=? AND gone_at IS NULL", (d["id"],)).fetchone()[0]
        d["gone"] = conn.execute("SELECT COUNT(*) FROM apartment_hits WHERE search_id=? AND gone_at IS NOT NULL", (d["id"],)).fetchone()[0]
        d["new"] = (conn.execute("SELECT COUNT(*) FROM apartment_hits WHERE search_id=? AND first_run=? AND gone_at IS NULL",
                                 (d["id"], run["id"])).fetchone()[0] if run and run["id"] != _first_run_id(conn, d["id"]) else 0)
        out.append(d)
    return out


def _first_run_id(conn: sqlite3.Connection, search_id: int) -> int | None:
    r = conn.execute("SELECT MIN(id) FROM apartment_runs WHERE search_id=?", (search_id,)).fetchone()
    return r[0]
