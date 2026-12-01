"""What the Home page shows from Hidden jobs: follow-ups due, changed career pages, hiring season."""
from __future__ import annotations

import sqlite3
from datetime import date

from modules.hidden_jobs import store


def summary(conn: sqlite3.Connection, today: date | None = None) -> dict:
    from modules.hidden_jobs.routes import SEASONS

    today = today or date.today()
    apps = store.list_applications(conn, today)
    due = [a for a in apps if a["follow_up_due"]]
    for a in due:
        a["days_late"] = (today - date.fromisoformat(a["follow_up_on"])).days
        sent = date.fromisoformat(a["sent_on"])
        a["sent_label"] = f"{sent.day} {sent:%b}"
    changed = [dict(r) for r in conn.execute(
        """SELECT e.id, e.name, e.industry FROM hj_checks c JOIN hj_employers e ON e.id = c.employer_id
           WHERE c.changed = 1 ORDER BY e.name""")]
    return {
        "due": due,
        "sent": len(apps),
        "replies": sum(1 for a in apps if a["reply"]),
        "changed": changed,
        "season_now": [s for s in SEASONS if today.month in s["months"]],
    }
