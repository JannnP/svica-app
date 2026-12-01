"""Where you work: the places flats are measured against, and the jobs that come with a room.

A target is a label (usually a person) and a town, typed in Filters, or a job you saved or applied to in Jobs.
Reading the Jobs table is read-only and tolerant: if Jobs has no table yet, there are simply no job targets."""
from __future__ import annotations

import re
import sqlite3

from core.settings import get_setting
from modules.jobs.regions import town_by_name

M = "apartments"

# Wording that means the employer offers a room or staff housing (German, English, French).
HOUSING_RE = re.compile(
    r"personalunterkunft|personalzimmer|personalhaus|personalwohn|mitarbeiterunterkunft|mitarbeiterzimmer|mitarbeiterhaus|"
    r"kost und logis|logis\b|unterkunft (?:vorhanden|m[öo]glich|inklusive|gestellt|wird gestellt|im haus|f[üu]r)|"
    r"zimmer (?:vorhanden|m[öo]glich|inklusive|im haus)|wohnm[öo]glichkeit|wohnen im haus|"
    r"staff (?:accommodation|housing|house|room|quarters|residence)|accommodation (?:is |can be )?(?:available|provided|included|offered)|"
    r"(?:free |shared )?housing (?:available|provided|included|offered)|room (?:and|&) board|live-in|"
    r"logement (?:de |du )?(?:personnel|disponible|fourni|inclus|possible|pour)|chambre (?:disponible|[àa] disposition|possible)|"
    r"h[ée]bergement (?:possible|inclus|fourni)", re.I)


def parse_lines(raw: str) -> tuple[list[dict], list[str]]:
    """'Luka, Zermatt' or just 'Zermatt', one per line -> (targets, lines whose town is not known)."""
    out, bad = [], []
    for i, line in enumerate(l.strip() for l in (raw or "").splitlines()):
        if not line:
            continue
        label, _, town = line.partition(",")
        if not town:
            label, town = line, line
        t = town_by_name(town.strip())
        if not t:
            bad.append(line)
            continue
        out.append({"id": f"m{i}", "label": f"{label.strip()} · {t['name']}" if label.strip() != t["name"] else t["name"],
                    "town": t["name"], "lat": t["lat"], "lon": t["lon"], "line": line})
    return out, bad


def manual_targets() -> list[dict]:
    return parse_lines(get_setting(M, "targets_raw", ""))[0]


def job_targets(conn: sqlite3.Connection) -> list[dict]:
    """Jobs you saved or applied to (that have a known place)."""
    try:
        rows = conn.execute(
            "SELECT id, title, company, location, lat, lon FROM listings "
            "WHERE status IN ('saved','applied') AND lat IS NOT NULL AND lon IS NOT NULL ORDER BY last_seen DESC LIMIT 20"
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    out, seen = [], set()
    for r in rows:
        key = (r["company"], r["location"])
        if key in seen:
            continue
        seen.add(key)
        name = (r["company"] or r["title"])[:28]
        out.append({"id": f"j{r['id']}", "label": f"{name} · {r['location']}".strip(" ·"), "town": r["location"],
                    "lat": r["lat"], "lon": r["lon"]})
    return out


def all_targets(conn: sqlite3.Connection) -> list[dict]:
    return manual_targets() + job_targets(conn)


def jobs_with_housing(conn: sqlite3.Connection, limit: int = 60) -> list[dict]:
    """Job ads (not hidden) whose text says the employer offers a room. Best score first."""
    try:
        rows = conn.execute(
            "SELECT id, title, company, location, canton, text, url, likelihood, tier, status FROM listings "
            "WHERE bucket != 'hidden' AND (status IS NULL OR status != 'not_for_me') "
            "ORDER BY likelihood DESC, last_seen DESC"
        ).fetchall()
    except sqlite3.OperationalError:
        return []
    out = []
    for r in rows:
        m = HOUSING_RE.search(r["text"] or "")
        if not m:
            continue
        s = max(0, m.start() - 60)
        out.append({**dict(r), "snippet": re.sub(r"\s+", " ", (r["text"] or "")[s:m.end() + 70]).strip()})
        if len(out) >= limit:
            break
    return out
