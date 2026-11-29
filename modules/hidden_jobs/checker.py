"""Opens each employer's career page and notes whether it loads and whether it changed."""
from __future__ import annotations

import hashlib
import sqlite3
import time

import requests
from bs4 import BeautifulSoup

from modules.hidden_jobs.store import record_check
from modules.jobs.sources import USER_AGENT
from modules.jobs.sources.html_site import page_text

# Sites whose terms forbid robots: listed with an Open link, but never fetched automatically.
NO_AUTO_CHECK = ("valjob.ch", "valjob.digital")


def text_fingerprint(html: str) -> str:
    text = page_text(BeautifulSoup(html, "html.parser"))
    return hashlib.sha1(" ".join(text.split()).encode()).hexdigest()


def check_careers(conn: sqlite3.Connection, employers: list[dict], session=None, pause: float = 1.0) -> dict:
    """Returns {"checked": n, "changed": [names], "broken": [names]}. Pages shared by several
    employers (one group portal) are fetched once."""
    if session is None:
        session = requests.Session()
        session.headers["User-Agent"] = USER_AGENT  # replaces the default python-requests one
    cache: dict[str, tuple] = {}
    result = {"checked": 0, "changed": [], "broken": []}
    for e in employers:
        url = e.get("careers_url")
        if not url or any(host in url for host in NO_AUTO_CHECK):
            continue
        if url not in cache:
            try:
                r = session.get(url, timeout=25)
                cache[url] = (r.ok, r.status_code, text_fingerprint(r.text) if r.ok else None,
                              None if r.ok else f"HTTP {r.status_code}")
            except requests.RequestException as exc:
                cache[url] = (False, None, None, f"{type(exc).__name__}: {exc}"[:200])
            time.sleep(pause)
        ok, status, fp, err = cache[url]
        changed = record_check(conn, e["id"], ok, status, fp, err)
        result["checked"] += 1
        if changed:
            result["changed"].append(e["name"])
        if not ok:
            result["broken"].append(e["name"])
    return result
