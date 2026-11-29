"""Swiss cantons, towns, language regions and distances."""
from __future__ import annotations

import csv
import math
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

DATA = Path(__file__).resolve().parent / "data" / "towns.csv"

# lang: de = German-speaking, fr = French-speaking, it = Italian-speaking, bi = German/French bilingual
CANTONS: dict[str, dict] = {
    "ZH": {"name": "Zürich", "lang": "de"}, "BE": {"name": "Bern", "lang": "bi"},
    "LU": {"name": "Luzern", "lang": "de"}, "UR": {"name": "Uri", "lang": "de"},
    "SZ": {"name": "Schwyz", "lang": "de"}, "OW": {"name": "Obwalden", "lang": "de"},
    "NW": {"name": "Nidwalden", "lang": "de"}, "GL": {"name": "Glarus", "lang": "de"},
    "ZG": {"name": "Zug", "lang": "de"}, "FR": {"name": "Fribourg", "lang": "bi"},
    "SO": {"name": "Solothurn", "lang": "de"}, "BS": {"name": "Basel-Stadt", "lang": "de"},
    "BL": {"name": "Basel-Landschaft", "lang": "de"}, "SH": {"name": "Schaffhausen", "lang": "de"},
    "AR": {"name": "Appenzell Ausserrhoden", "lang": "de"}, "AI": {"name": "Appenzell Innerrhoden", "lang": "de"},
    "SG": {"name": "St. Gallen", "lang": "de"}, "GR": {"name": "Graubünden", "lang": "de"},
    "AG": {"name": "Aargau", "lang": "de"}, "TG": {"name": "Thurgau", "lang": "de"},
    "TI": {"name": "Ticino", "lang": "it"}, "VD": {"name": "Vaud", "lang": "fr"},
    "VS": {"name": "Valais", "lang": "bi"}, "NE": {"name": "Neuchâtel", "lang": "fr"},
    "GE": {"name": "Geneva", "lang": "fr"}, "JU": {"name": "Jura", "lang": "fr"},
}
LANG_NAMES = {"de": "German-speaking", "fr": "French-speaking", "it": "Italian-speaking", "bi": "Bilingual"}
CANTON_RE = re.compile(r"\b(" + "|".join(CANTONS) + r")\b")


def _fold(s: str) -> str:
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode()
    return re.sub(r"\s+", " ", s.lower()).strip()


@lru_cache(maxsize=None)
def towns() -> list[dict]:
    out = []
    with DATA.open(encoding="utf-8") as f:
        for row in csv.DictReader(f):
            names = [row["name"]] + [a for a in row["aliases"].split("|") if a]
            out.append({
                "name": row["name"], "canton": row["canton"], "lat": float(row["lat"]), "lon": float(row["lon"]),
                "lang": row["lang"] or CANTONS[row["canton"]]["lang"],
                "keys": sorted({_fold(n) for n in names}, key=len, reverse=True),
            })
    return out


def resolve_place(text: str | None) -> tuple[str | None, str | None, float | None, float | None]:
    """Best guess of (town, canton, lat, lon) from a free-text location such as 'Biel/Bienne BE'."""
    if not text:
        return None, None, None, None
    folded = f" {_fold(text)} "
    best = None
    for t in towns():
        for key in t["keys"]:
            if re.search(r"(?<![a-z])" + re.escape(key) + r"(?![a-z])", folded):
                if best is None or len(key) > best[1]:
                    best = (t, len(key))
                break
    canton_m = _canton_code(text)
    if best:
        t = best[0]
        return t["name"], t["canton"], t["lat"], t["lon"]
    if canton_m:
        return None, canton_m.group(1), None, None
    return None, None, None, None


# "AG" is also the company suffix (MANPOWER AG, Coop Genossenschaft AG): only count it as Aargau where it reads
# like a place: "(AG)", ", AG", "Kanton AG", "5400 Baden AG", or the whole text being just "AG".
AARGAU_OK = re.compile(r"(\(\s*AG\s*\)|,\s*AG\b|kanton\s+AG\b|\b\d{4}\s+[\w.-]+(\s+[\w.-]+)?\s+AG\b|^\s*AG\s*$)",
                       re.IGNORECASE)


def _canton_code(text: str):
    for m in CANTON_RE.finditer(text):
        if m.group(1) != "AG":
            return m
        ok = AARGAU_OK.search(text, max(0, m.start() - 40), m.end() + 1)
        if ok and ok.end() >= m.end():
            return m
    return None


def town_by_name(name: str) -> dict | None:
    key = _fold(name)
    for t in towns():
        if key in t["keys"]:
            return t
    return None


def language_region(town: str | None, canton: str | None) -> str | None:
    if town:
        t = town_by_name(town)
        if t:
            return t["lang"]
    if canton in CANTONS:
        return CANTONS[canton]["lang"]
    return None


def distance_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))
