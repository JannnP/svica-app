"""What the Home page shows from Jobs: last scan, the best ads still to act on, and simple counts."""
from __future__ import annotations

import sqlite3
from datetime import datetime

from modules.jobs.models import list_listings
from modules.jobs.regions import language_region
from modules.jobs.sources import all_sources

TOP_N = 5
STALE_HOURS = 48  # a scan older than this is shown as a reminder


def ago(iso: str | None, now: datetime | None = None) -> str:
    """'just now', '3 h ago', 'yesterday', '4 days ago' from an ISO timestamp."""
    if not iso:
        return ""
    now = now or datetime.now()
    try:
        then = datetime.fromisoformat(iso)
    except ValueError:
        return iso[:16].replace("T", " ")
    secs = max(0, (now - then).total_seconds())
    if secs < 90:
        return "just now"
    if secs < 3600:
        return f"{int(secs // 60)} min ago"
    if secs < 24 * 3600:
        return f"{int(secs // 3600)} h ago"
    days = int(secs // 86400)
    return "yesterday" if days == 1 else f"{days} days ago"


def summary(conn: sqlite3.Connection) -> dict:
    # Same place filter as the Jobs page, so the numbers match what you see there
    from modules.jobs.routes import _near_filter, prefs

    p = prefs()
    cantons = set(p["cantons"]) if p["cantons"] is not None else None

    good = _near_filter(list_listings(conn, {"good"}, cantons), p)
    todo = [r for r in good if not r["status"]]
    # new ones first, then the existing order (chance score)
    todo.sort(key=lambda r: not r["is_new"])
    for r in todo[:TOP_N]:
        r["lang_region"] = language_region(r["location"], r["canton"])

    possible_likely = [r for r in _near_filter(list_listings(conn, {"possible"}, cantons), p)
                       if not r["status"] and r["tier"] == "likely"]

    runs = [dict(r) for r in conn.execute("SELECT * FROM source_runs ORDER BY ran_at DESC")]
    names = {s.id: s.name for s in all_sources()}
    last = runs[0]["ran_at"] if runs else None
    stale = False
    if last:
        try:
            stale = (datetime.now() - datetime.fromisoformat(last)).total_seconds() > STALE_HOURS * 3600
        except ValueError:
            pass

    def count(status: str) -> int:
        return len(_near_filter(list_listings(conn, None, cantons, status=status), p))

    return {
        "any_ads": conn.execute("SELECT 1 FROM listings LIMIT 1").fetchone() is not None,
        "last_scan": last,
        "last_scan_ago": ago(last),
        "stale": stale,
        "broken": [names.get(r["source"], r["source"]) for r in runs if r["error"]],
        "new_good": sum(1 for r in todo if r["is_new"]),
        "todo_count": len(todo),
        "top": todo[:TOP_N],
        "likely_count": len(possible_likely),
        "saved": count("saved"),
        "applied": count("applied"),
    }
