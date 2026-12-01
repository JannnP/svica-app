"""Runs every automatic source, scores the ads and stores them. One broken site never stops the scan."""
from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path

from modules.jobs.matcher import score
from modules.jobs.models import close_expired, mark_all_seen, record_source_run, refresh_live, upsert_listing
from modules.jobs.regions import resolve_place
from modules.jobs.sources import SearchQuery, Source

FAMILIES_FILE = Path(__file__).resolve().parent / "rules" / "families.json"

# The search words the app used before matcher v2; a saved list equal to this is treated as "not customised".
OLD_DEFAULT_KEYWORDS = [
    "English", "Englisch", "Quereinsteiger", "ohne Erfahrung", "sans expérience",
    "Hilfskraft", "Mitarbeiter Housekeeping", "Zimmermädchen", "Küchenhilfe", "Abwasch",
    "Reinigung", "Lager", "Produktion", "Service Saison", "Hotel Saison",
    "Femme de chambre", "Aide de cuisine", "Plongeur", "Nettoyage", "Manutentionnaire",
    "Opérateur", "Horlogerie", "Uhren", "Kellner", "Barista",
]


def families() -> dict[str, dict]:
    """Job families: id -> {"label", "keywords", "jobroom_codes"} (from rules/families.json)."""
    return json.loads(FAMILIES_FILE.read_text(encoding="utf-8"))["families"]


def keywords_for(chosen: set[str] | None = None) -> list[str]:
    """Scan search words for the chosen job families (None = all), without repeats."""
    out: list[str] = []
    for fid, fam in families().items():
        if chosen is None or fid in chosen:
            out += [k for k in fam["keywords"] if k not in out]
    return out


def jobroom_codes_for(chosen: set[str] | None = None) -> list[str]:
    out: list[str] = []
    for fid, fam in families().items():
        if chosen is None or fid in chosen:
            out += [c for c in fam.get("jobroom_codes", []) if c not in out]
    return out


DEFAULT_KEYWORDS = keywords_for()


@dataclass
class ScanReport:
    per_source: dict[str, dict] = field(default_factory=dict)   # id -> {"name", "count", "error"}
    new: int = 0

    @property
    def total(self) -> int:
        return sum(v["count"] for v in self.per_source.values())


def _fill_place(listing) -> None:
    if listing.canton and listing.lat is not None:
        return
    town, canton, lat, lon = resolve_place(listing.location) if listing.location else (None, None, None, None)
    if not canton:
        town, canton, lat, lon = resolve_place(f"{listing.title} {listing.text[:600]}")
    listing.canton = listing.canton or canton
    if listing.lat is None:
        listing.lat, listing.lon = lat, lon
    if not listing.location and town:
        listing.location = town


def translate_bits(conn: sqlite3.Connection, items) -> None:
    """Translate the titles and quoted chips of non-English ads into the cache (fast; full texts only on click).
    items: (ad_language, title, reasons). Never fails a scan: without models the originals are shown."""
    from modules.jobs import translate

    by_lang: dict[str, list[str]] = {}
    for ad_lang, title, reasons in items:
        for text in translate.listing_texts(title, reasons):
            lang = translate.text_lang(text, ad_lang)
            if lang:
                by_lang.setdefault(lang, []).append(text)
    for lang, texts in by_lang.items():
        try:
            translate.translate(conn, texts, lang)
        except Exception:  # noqa: BLE001 - translation is a nice-to-have
            pass


def store_listings(conn: sqlite3.Connection, listings, skills: set[str], families: set[str] | None = None) -> int:
    """Score and store listings. Returns how many were new."""
    new = 0
    bits = []
    for lst in listings:
        _fill_place(lst)
        before = conn.execute("SELECT 1 FROM listings WHERE source=? AND source_id=?",
                              (lst.source, lst.source_id)).fetchone()
        res = score(lst, skills, families)
        upsert_listing(conn, lst, res)
        bits.append((res.ad_language, lst.title, res.reasons))
        new += before is None
    translate_bits(conn, bits)
    return new


def run_scan(conn: sqlite3.Connection, sources: list[Source], skills: set[str], query: SearchQuery,
             families: set[str] | None = None, progress=None) -> ScanReport:
    """Scan every automatic source. `progress(event, source, info)` is optional: event is "start" before a site is
    fetched and "done" after it (info = that site's result), so a background runner can show where it is."""
    mark_all_seen(conn)
    report = ScanReport()
    for src in sources:
        if src.mode != "auto":
            continue
        if progress:
            progress("start", src, None)
        src.live_ids = None
        src.backlog = 0
        known = {r["source_id"] for r in conn.execute("SELECT source_id FROM listings WHERE source=?", (src.id,))}
        try:
            listings = src.fetch(query, known)
            n_new = store_listings(conn, listings, skills, families)
            live = refresh_live(conn, src.id, src.live_ids, src.live_complete) if src.live_ids else {"closed": 0}
            report.per_source[src.id] = {"name": src.name, "count": len(listings), "new": n_new, "error": None,
                                         "closed": live["closed"], "backlog": src.backlog}
            report.new += n_new
            record_source_run(conn, src.id, len(listings), None)
        except Exception as exc:  # noqa: BLE001 - any failure of one site is reported, not raised
            msg = f"{type(exc).__name__}: {exc}"[:300]
            report.per_source[src.id] = {"name": src.name, "count": 0, "new": 0, "error": msg}
            record_source_run(conn, src.id, 0, msg)
        if progress:
            progress("done", src, report.per_source[src.id])
    close_expired(conn)
    return report


def rescore_all(conn: sqlite3.Connection, skills: set[str], families: set[str] | None = None) -> int:
    """Re-apply the rules to every stored ad (after you change skills or edit rule files)."""
    from modules.jobs.models import Listing

    rows = conn.execute("SELECT * FROM listings").fetchall()
    bits = []
    for r in rows:
        lst = Listing(r["source"], r["source_id"], r["title"], r["company"] or "", r["location"] or "",
                      r["canton"], r["text"] or "", r["url"] or "", r["posted"], None, r["lat"], r["lon"],
                      expires=r["expires"], extra=json.loads(r["extra"] or "{}"))
        res = score(lst, skills, families)
        upsert_listing(conn, lst, res, commit=False)  # one commit at the end: a commit per ad is slow on disk
        bits.append((res.ad_language, lst.title, res.reasons))
    conn.commit()
    translate_bits(conn, bits)
    return len(rows)
