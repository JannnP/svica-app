"""Opens each employer's career page and notes whether it loads and whether it changed."""
from __future__ import annotations

import hashlib
import sqlite3
import time
from typing import Callable

import requests
from bs4 import BeautifulSoup

from modules.hidden_jobs.store import record_check
from modules.jobs.sources import USER_AGENT
from modules.jobs.sources.html_site import page_text

# Sites whose terms forbid robots: listed with an Open link, but never fetched automatically.
NO_AUTO_CHECK = ("valjob.ch", "valjob.digital")
PAUSE = 3.0   # seconds between two real page requests: be polite, a site may block an IP that hammers it


def is_manual_only(url: str | None) -> bool:
    return bool(url) and any(host in url for host in NO_AUTO_CHECK)


def checkable(employers: list[dict]) -> list[dict]:
    """The employers a check will open: those with a career page that may be fetched by a program."""
    return [e for e in employers if e.get("careers_url") and not is_manual_only(e["careers_url"])]


def text_fingerprint(html: str) -> str:
    text = page_text(BeautifulSoup(html, "html.parser"))
    return hashlib.sha1(" ".join(text.split()).encode()).hexdigest()


def check_careers(conn: sqlite3.Connection, employers: list[dict], session=None, pause: float = PAUSE,
                  progress: Callable[[str, dict, dict | None], None] | None = None) -> dict:
    """Returns {"checked", "changed", "broken", "baseline", "unchanged"} (the last four are lists of names).
    Pages shared by several employers (one group portal) are fetched once. `progress(event, employer, info)` is
    called with "start" before each employer and "done" (info = {"outcome", "error"}) after it."""
    if session is None:
        session = requests.Session()
        session.headers["User-Agent"] = USER_AGENT  # replaces the default python-requests one
    cache: dict[str, tuple] = {}
    result = {"checked": 0, "changed": [], "broken": [], "baseline": [], "unchanged": []}
    fetched = False
    for e in checkable(employers):
        url = e["careers_url"]
        if progress:
            progress("start", e, None)
        if url not in cache:
            if fetched:
                time.sleep(pause)   # pause between requests, never after the last one
            fetched = True
            try:
                r = session.get(url, timeout=25)
                cache[url] = (r.ok, r.status_code, text_fingerprint(r.text) if r.ok else None,
                              None if r.ok else f"HTTP {r.status_code}")
            except requests.RequestException as exc:
                cache[url] = (False, None, None, f"{type(exc).__name__}: {exc}"[:200])
        ok, status, fp, err = cache[url]
        outcome = record_check(conn, e["id"], ok, status, fp, err)
        result["checked"] += 1
        result[{"changed": "changed", "broken": "broken", "baseline": "baseline", "unchanged": "unchanged"}[outcome]].append(e["name"])
        if progress:
            progress("done", e, {"outcome": outcome, "error": err})
    return result
