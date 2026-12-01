"""Job listings: the common format every source returns, and the database store."""
from __future__ import annotations

import json
import sqlite3
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class Listing:
    source: str
    source_id: str
    title: str
    company: str
    location: str
    canton: Optional[str]
    text: str
    url: str
    posted: Optional[str] = None
    language: Optional[str] = None
    lat: Optional[float] = None
    lon: Optional[float] = None
    expires: Optional[str] = None   # when the ad stops being online (Job-Room endDate, JSON-LD validThrough)
    extra: dict = field(default_factory=dict)  # structured fields the site gave (workload, start, pay ...), see facts.extract


@dataclass
class Reason:
    group: str      # "language" | "experience" | "skill" | "ad_language"
    phrase: str     # the words found in the ad (or a short explanation)
    effect: str     # "ok" | "problem" | "cap"


@dataclass
class MatchResult:
    bucket: str                 # "good" | "possible" | "hidden"
    confidence: str             # "high" | "medium" | "low"
    reasons: list[Reason] = field(default_factory=list)
    ad_language: str = "en"
    scam_flags: list[str] = field(default_factory=list)
    likelihood: int = 0         # 0-100 for Good and Possible ads (modules/jobs/likelihood.py), 0 for Hidden
    tier: str = ""              # "good" | "likely" | "maybe" | "long_shot" ("" for Hidden)
    notes: list[str] = field(default_factory=list)  # why the likelihood is what it is, in English
    facts: dict = field(default_factory=dict)       # modules/jobs/facts.py: housing, contract, workload, start, pay ...


STATUSES = ("saved", "applied", "not_for_me")


def init_db(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS listings (
            id INTEGER PRIMARY KEY,
            source TEXT NOT NULL,
            source_id TEXT NOT NULL,
            title TEXT NOT NULL,
            company TEXT,
            location TEXT,
            canton TEXT,
            lat REAL, lon REAL,
            text TEXT,
            url TEXT,
            posted TEXT,
            bucket TEXT NOT NULL,
            confidence TEXT NOT NULL,
            ad_language TEXT,
            reasons TEXT NOT NULL,
            scam_flags TEXT NOT NULL,
            status TEXT,
            is_new INTEGER NOT NULL DEFAULT 1,
            first_seen TEXT NOT NULL,
            last_seen TEXT NOT NULL,
            UNIQUE (source, source_id)
        );
        CREATE TABLE IF NOT EXISTS source_runs (
            source TEXT PRIMARY KEY,
            ran_at TEXT NOT NULL,
            count INTEGER NOT NULL,
            error TEXT
        );
        CREATE TABLE IF NOT EXISTS scan_runs (
            id INTEGER PRIMARY KEY,
            started_at TEXT NOT NULL,
            finished_at TEXT,
            status TEXT NOT NULL DEFAULT 'running',   -- running | done | error | interrupted
            total_ads INTEGER NOT NULL DEFAULT 0,
            new_ads INTEGER NOT NULL DEFAULT 0,
            error TEXT
        );
        CREATE TABLE IF NOT EXISTS scan_run_sources (
            run_id INTEGER NOT NULL REFERENCES scan_runs(id) ON DELETE CASCADE,
            source TEXT NOT NULL,
            name TEXT NOT NULL,
            started_at TEXT NOT NULL,
            secs REAL NOT NULL DEFAULT 0,
            count INTEGER NOT NULL DEFAULT 0,          -- ads the site returned
            new INTEGER NOT NULL DEFAULT 0,            -- of those, never seen before
            error TEXT,
            PRIMARY KEY (run_id, source)
        );
        """
    )
    # a scan that was running when the app stopped will never finish
    conn.execute("UPDATE scan_runs SET status='interrupted', finished_at=started_at WHERE status='running'")
    # columns added after the first version: old databases get them here
    have = {r[1] for r in conn.execute("PRAGMA table_info(listings)")}
    for col, decl in (("likelihood", "INTEGER NOT NULL DEFAULT 0"), ("tier", "TEXT NOT NULL DEFAULT ''"),
                      ("notes", "TEXT NOT NULL DEFAULT '[]'"), ("expires", "TEXT"), ("closed_at", "TEXT"),
                      ("missed", "INTEGER NOT NULL DEFAULT 0"), ("facts", "TEXT NOT NULL DEFAULT '{}'"),
                      ("extra", "TEXT NOT NULL DEFAULT '{}'")):
        if col not in have:
            conn.execute(f"ALTER TABLE listings ADD COLUMN {col} {decl}")
    conn.commit()
    from modules.jobs.translate import init_db as init_translations

    init_translations(conn)


def clear_results(conn: sqlite3.Connection) -> int:
    """Delete every stored ad except the ones marked Saved or Applied. Returns how many were deleted."""
    n = conn.execute("DELETE FROM listings WHERE status IS NULL OR status NOT IN ('saved', 'applied')").rowcount
    conn.commit()
    return n


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def upsert_listing(conn: sqlite3.Connection, listing: Listing, result: MatchResult, commit: bool = True) -> int:
    """Insert or refresh a listing. Keeps the user's status; 'new' only on first sight."""
    reasons = json.dumps([asdict(r) for r in result.reasons], ensure_ascii=False)
    notes = json.dumps(result.notes, ensure_ascii=False)
    flags = json.dumps(result.scam_flags, ensure_ascii=False)
    now = _now()
    conn.execute(
        """
        INSERT INTO listings (source, source_id, title, company, location, canton, lat, lon, text, url,
                              posted, bucket, confidence, ad_language, reasons, scam_flags,
                              likelihood, tier, notes, is_new, first_seen, last_seen, expires, facts, extra)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,1,?,?,?,?,?)
        ON CONFLICT (source, source_id) DO UPDATE SET
            title=excluded.title, company=excluded.company, location=excluded.location,
            canton=excluded.canton, lat=excluded.lat, lon=excluded.lon, text=excluded.text,
            url=excluded.url, posted=excluded.posted, bucket=excluded.bucket,
            confidence=excluded.confidence, ad_language=excluded.ad_language,
            reasons=excluded.reasons, scam_flags=excluded.scam_flags, likelihood=excluded.likelihood,
            tier=excluded.tier, notes=excluded.notes, last_seen=excluded.last_seen,
            expires=COALESCE(excluded.expires, listings.expires), facts=excluded.facts,
            extra=CASE WHEN excluded.extra != '{}' THEN excluded.extra ELSE listings.extra END
        """,
        (listing.source, listing.source_id, listing.title, listing.company, listing.location,
         listing.canton, listing.lat, listing.lon, listing.text, listing.url, listing.posted,
         result.bucket, result.confidence, result.ad_language, reasons, flags,
         result.likelihood, result.tier, notes, now, now, listing.expires,
         json.dumps(result.facts, ensure_ascii=False), json.dumps(listing.extra or {}, ensure_ascii=False)),
    )
    if commit:
        conn.commit()
    row = conn.execute(
        "SELECT id FROM listings WHERE source = ? AND source_id = ?", (listing.source, listing.source_id)
    ).fetchone()
    return row["id"]


def list_listings(conn: sqlite3.Connection, buckets: set[str] | None = None,
                  cantons: set[str] | None = None, status: str | None = None,
                  include_not_for_me: bool = False, include_closed: bool = False) -> list[dict]:
    """Return listings as dicts. cantons=None means all of Switzerland.
    Listings with an unknown canton are always kept, so nothing silently disappears."""
    sql = "SELECT * FROM listings WHERE 1=1"
    args: list = []
    if buckets:
        sql += f" AND bucket IN ({','.join('?' * len(buckets))})"
        args += sorted(buckets)
    if cantons is not None:
        sql += f" AND (canton IS NULL OR canton IN ({','.join('?' * len(cantons)) or 'NULL'}))"
        args += sorted(cantons)
    if not include_closed:  # ads that went offline stay only when you saved or applied to them
        sql += " AND (closed_at IS NULL OR status IN ('saved', 'applied'))"
    if status:
        sql += " AND status = ?"
        args.append(status)
    elif not include_not_for_me:
        sql += " AND (status IS NULL OR status != 'not_for_me')"
    # most likely first (the colour tiers follow from it), then new ones, then the most recently seen
    sql += (" ORDER BY likelihood DESC, is_new DESC, CASE confidence WHEN 'high' THEN 0 WHEN 'medium' THEN 1 ELSE 2 END,"
            " last_seen DESC")
    rows = []
    for r in conn.execute(sql, args).fetchall():
        d = dict(r)
        d["reasons"] = json.loads(d["reasons"])
        d["scam_flags"] = json.loads(d["scam_flags"])
        d["notes"] = json.loads(d.get("notes") or "[]")
        d["facts"] = json.loads(d.get("facts") or "{}")
        rows.append(d)
    return collapse_duplicates(rows)


_NOISE = re.compile(r"\([^)]*\)|\b\d{1,3}\s*(?:-\s*\d{1,3}\s*)?%|\b[mwfdi](?:\s*[/|*:]\s*[mwfdi])+\b|[^a-z0-9äöüéèàç ]", re.I)


def _dup_key(r: dict) -> tuple | None:
    """Same company + same job title + same town = the same vacancy shown on two sites. None = too vague to compare."""
    company = _NOISE.sub(" ", (r.get("company") or "").lower())
    title = _NOISE.sub(" ", (r.get("title") or "").lower())
    company, title = " ".join(company.split()), " ".join(title.split())
    place = " ".join(_NOISE.sub(" ", (r.get("location") or "").lower()).split())
    if len(company) < 3 or len(title) < 4 or "staffing" in company or not place:
        return None
    return (company, title, place)


def collapse_duplicates(rows: list[dict]) -> list[dict]:
    """Keep one card per vacancy found on several sites. The first row wins (rows arrive best-first); the ones it
    hides are named in `also_on`. Ads you saved or applied to are never hidden."""
    seen: dict[tuple, dict] = {}
    out = []
    for r in rows:
        key = _dup_key(r)
        keep = r.get("status") in ("saved", "applied")
        if key is None or keep:
            out.append(r)
            continue
        first = seen.get(key)
        if first is None or first["source"] == r["source"]:
            seen.setdefault(key, r)
            out.append(r)
        else:
            first.setdefault("also_on", [])
            if r["source"] not in first["also_on"]:
                first["also_on"].append(r["source"])
    return out


def count_by_bucket(conn: sqlite3.Connection, cantons: set[str] | None = None) -> dict[str, int]:
    counts = {"good": 0, "possible": 0, "hidden": 0}
    for row in list_listings(conn, None, cantons):
        counts[row["bucket"]] = counts.get(row["bucket"], 0) + 1
    return counts


def set_status(conn: sqlite3.Connection, listing_id: int, status: str | None) -> None:
    if status is not None and status not in STATUSES:
        raise ValueError(f"unknown status {status!r}")
    conn.execute("UPDATE listings SET status = ? WHERE id = ?", (status, listing_id))
    conn.commit()


CLOSE_AFTER_MISSES = 2   # scans in a row a complete source must not list an ad before it counts as closed
MIN_LIVE_SHARE = 0.5     # a list far shorter than what we hold means the site broke, not that ads closed


def refresh_live(conn: sqlite3.Connection, source: str, live_ids: set[str], complete: bool) -> dict:
    """Apply what a source said is online right now. Ads it lists get a fresh last_seen and come back if they were
    closed. If the list is complete (a sitemap), ads missing from it twice in a row are marked closed; a list much
    shorter than what we hold is ignored (the site changed, the ads did not all close)."""
    now = _now()
    stored = {r["source_id"]: r for r in conn.execute(
        "SELECT source_id, closed_at, missed FROM listings WHERE source=?", (source,))}
    present = [i for i in live_ids if i in stored]
    for i in range(0, len(present), 500):
        chunk = present[i:i + 500]
        conn.execute(f"UPDATE listings SET last_seen=?, missed=0, closed_at=NULL WHERE source=? AND source_id IN ({','.join('?' * len(chunk))})",
                     (now, source, *chunk))
    closed = 0
    open_ids = [i for i, r in stored.items() if r["closed_at"] is None]
    if complete and open_ids and len(live_ids) >= MIN_LIVE_SHARE * len(open_ids):
        gone = [i for i in open_ids if i not in live_ids]
        for i in range(0, len(gone), 500):
            chunk = gone[i:i + 500]
            conn.execute(f"UPDATE listings SET missed=missed+1 WHERE source=? AND source_id IN ({','.join('?' * len(chunk))})", (source, *chunk))
        closed += conn.execute("UPDATE listings SET closed_at=? WHERE source=? AND closed_at IS NULL AND missed>=?",
                               (now, source, CLOSE_AFTER_MISSES)).rowcount
    conn.commit()
    return {"seen": len(present), "closed": closed}


def close_expired(conn: sqlite3.Connection) -> int:
    """Mark ads whose own end date has passed (Job-Room endDate, JSON-LD validThrough) as closed."""
    today = datetime.now().date().isoformat()
    n = conn.execute("UPDATE listings SET closed_at=? WHERE closed_at IS NULL AND expires IS NOT NULL AND substr(expires,1,10) < ?",
                     (_now(), today)).rowcount
    conn.commit()
    return n


def mark_all_seen(conn: sqlite3.Connection) -> None:
    conn.execute("UPDATE listings SET is_new = 0")
    conn.commit()


def record_source_run(conn: sqlite3.Connection, source: str, count: int, error: str | None) -> None:
    conn.execute(
        "INSERT INTO source_runs (source, ran_at, count, error) VALUES (?,?,?,?)"
        " ON CONFLICT(source) DO UPDATE SET ran_at=excluded.ran_at, count=excluded.count, error=excluded.error",
        (source, _now(), count, error),
    )
    conn.commit()


def source_runs(conn: sqlite3.Connection) -> dict[str, dict]:
    return {r["source"]: dict(r) for r in conn.execute("SELECT * FROM source_runs").fetchall()}
