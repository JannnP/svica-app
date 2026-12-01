"""Scan history: one row per scan run, one row per site per run. Written by the background scan, read by the history pages."""
from __future__ import annotations

import re
import sqlite3
from datetime import datetime


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def start_run(conn: sqlite3.Connection) -> int:
    cur = conn.execute("INSERT INTO scan_runs (started_at) VALUES (?)", (_now(),))
    conn.commit()
    return cur.lastrowid


def record_site(conn, run_id: int, source: str, name: str, started_at: str, secs: float, count: int, new: int,
                error: str | None) -> None:
    conn.execute(
        "INSERT OR REPLACE INTO scan_run_sources (run_id, source, name, started_at, secs, count, new, error)"
        " VALUES (?,?,?,?,?,?,?,?)", (run_id, source, name, started_at, secs, count, new, error))
    conn.commit()


def finish_run(conn, run_id: int, total_ads: int, new_ads: int, error: str | None = None) -> None:
    conn.execute("UPDATE scan_runs SET finished_at=?, status=?, total_ads=?, new_ads=?, error=? WHERE id=?",
                 (_now(), "error" if error else "done", total_ads, new_ads, error, run_id))
    conn.commit()


def _secs(a: str | None, b: str | None) -> float | None:
    try:
        return (datetime.fromisoformat(b) - datetime.fromisoformat(a)).total_seconds()
    except (TypeError, ValueError):
        return None


def list_runs(conn, limit: int = 50) -> list[dict]:
    """Newest first, each with counts of sites that worked / failed / found something new."""
    out = []
    for r in conn.execute("SELECT * FROM scan_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall():
        d = dict(r)
        sites = conn.execute("SELECT error, new FROM scan_run_sources WHERE run_id=?", (r["id"],)).fetchall()
        d["sites"] = len(sites)
        d["failed"] = sum(1 for x in sites if x["error"])
        d["with_new"] = sum(1 for x in sites if not x["error"] and x["new"])
        d["secs"] = _secs(r["started_at"], r["finished_at"])
        out.append(d)
    return out


def failing_streaks(conn, upto_run: int | None = None) -> dict[str, int]:
    """source -> number of runs in a row (ending at `upto_run`, default the latest) in which it failed. Only > 0."""
    streaks: dict[str, int] = {}
    alive: set[str] | None = None
    for run in conn.execute("SELECT id FROM scan_runs WHERE status != 'running' AND (? IS NULL OR id <= ?) ORDER BY id DESC",
                            (upto_run, upto_run)).fetchall():
        rows = conn.execute("SELECT source, error FROM scan_run_sources WHERE run_id=?", (run["id"],)).fetchall()
        alive = {r["source"] for r in rows if r["error"]} if alive is None else alive & {r["source"] for r in rows if r["error"]}
        if not alive:
            break
        for s in alive:
            streaks[s] = streaks.get(s, 0) + 1
    return streaks


def get_run(conn, run_id: int) -> dict | None:
    r = conn.execute("SELECT * FROM scan_runs WHERE id=?", (run_id,)).fetchone()
    if not r:
        return None
    run = dict(r)
    run["secs"] = _secs(r["started_at"], r["finished_at"])
    streaks = failing_streaks(conn, run_id)
    end = r["finished_at"] or _now()
    sites = []
    for x in conn.execute("SELECT * FROM scan_run_sources WHERE run_id=? ORDER BY started_at", (run_id,)).fetchall():
        d = dict(x)
        d["streak"] = streaks.get(x["source"], 0) if x["error"] else 0
        d["friendly"] = friendly_error(x["error"]) if x["error"] else None
        d["ads"] = []
        d["more"] = 0
        if x["new"]:
            ads = conn.execute(
                "SELECT id, title, company, location, url, likelihood, tier FROM listings"
                " WHERE source=? AND first_seen >= ? AND first_seen <= ? ORDER BY likelihood DESC",
                (x["source"], x["started_at"], end)).fetchall()
            d["ads"] = [dict(a) for a in ads[:15]]
            d["more"] = max(0, len(ads) - 15)
        sites.append(d)
    # what needs attention first: failed, then sites with new ads, then the quiet ones
    sites.sort(key=lambda d: (0 if d["error"] else 1 if d["new"] else 2))
    run["sites"] = sites
    run["failed"] = sum(1 for d in sites if d["error"])
    run["with_new"] = sum(1 for d in sites if not d["error"] and d["new"])
    return run


# (pattern, long explanation, short label for the island)
_RULES = [
    (r"\b(401|403)\b|forbidden|captcha|cloudflare|access denied",
     "The site refused the request (bot protection). This often passes by itself; if it keeps failing, use Other sites (bookmark).",
     "Blocked"),
    (r"\b(404|410)\b|not found",
     "The page was not found. The site may have changed its address.", "Not found"),
    (r"\b(429)\b|too many requests|rate",
     "Too many requests in a short time. The site asked us to slow down.", "Too many requests"),
    (r"\b5\d\d\b|server error|bad gateway|unavailable",
     "The site itself has a problem right now. Try again later.", "Site is down"),
    (r"timeout|timed out",
     "The site did not answer in time.", "Timed out"),
    (r"connection|resolve|network|ssl|certificate|name or service",
     "Could not reach the site. Check the internet connection.", "Can't connect"),
    (r"json|keyerror|indexerror|typeerror|attributeerror|parse|decode|unexpected",
     "The page looks different than expected, so the reader no longer understands it. The scraper needs updating.",
     "Page changed"),
]


def _match(raw: str | None) -> tuple[str, str]:
    for pattern, text, short in _RULES:
        if re.search(pattern, raw or "", re.I):
            return text, short
    return "Something went wrong while reading this site.", "Error"


def friendly_error(raw: str | None) -> str:
    return _match(raw)[0] if raw else ""


def short_error(raw: str | None) -> str:
    """Two or three words for tight places (the scan island)."""
    return _match(raw)[1] if raw else ""
