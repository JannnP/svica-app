"""Job-Room (job-room.ch / arbeit.swiss), the Swiss government job site run by SECO.

Uses the same public JSON API the website itself uses. No login needed.
Its legal notice restricts republishing content, not personal reading, so the app only
reads ads for you and links back to the original.

The search answer only holds a short highlighted snippet of each ad, so the full text of
each NEW ad is read from the ad's own API address (one request per second, capped per scan).
robots.txt disallows the HTML ad pages (/job-search/), which the app never fetches; it only
links to them for you to open.
"""
from __future__ import annotations

import html
import re

from modules.jobs.models import Listing
from modules.jobs.sources import SearchQuery, Source

BASE = "https://www.job-room.ch"
SEARCH = BASE + "/jobadservice/api/jobAdvertisements/_search"
DETAIL = BASE + "/jobadservice/api/jobAdvertisements/{id}"
AD_URL = BASE + "/job-search/{id}"
PAGE_SIZE = 100
MAX_DETAILS_PER_SCAN = 150  # full-text requests per scan; the rest come in the next scan
FIRST_SCAN_FACTOR = 2       # the first scan has 30 days of ads to read: twice the full-text budget


def _clean(text: str | None) -> str:
    text = re.sub(r"<br\s*/?>|</p>|</li>", "\n", text or "", flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    # some ads (fed in from other job boards) are Markdown
    for _ in range(2):  # escaped characters, sometimes escaped twice: \\* -> \* -> *
        text = re.sub(r"\\([\\|*_#\[\]()+.!<>-])", r"\1", text)
    text = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", text)            # images
    text = re.sub(r"\[([^\]]*)\]\(<?[^)]*>?\)", r"\1", text)     # links -> their text
    text = re.sub(r"\*\*|__", "", text)                          # bold
    return re.sub(r"[ \t]+", " ", html.unescape(text)).strip()


def pick_description(descriptions: list[dict] | None) -> tuple[str, str]:
    """Job-Room's language tags are unreliable, so take the longest description,
    preferring an English one when it exists."""
    descriptions = [d for d in (descriptions or []) if d]
    if not descriptions:
        return "", ""
    english = [d for d in descriptions if (d.get("languageIsoCode") or "").lower() == "en" and d.get("description")]
    best = english[0] if english else max(descriptions, key=lambda d: len(d.get("description") or ""))
    return _clean(best.get("title")), _clean(best.get("description"))


LEVEL_PHRASES = {
    # Job-Room's structured language field -> wording the matcher understands
    "de": {"BASIC": "German A2", "INTERMEDIATE": "German B1 required", "PROFICIENT": "fluent German required"},
    "fr": {"BASIC": "French A2 required", "INTERMEDIATE": "French B1 required", "PROFICIENT": "fluent French required"},
    "en": {"BASIC": "English required", "INTERMEDIATE": "English required", "PROFICIENT": "English required"},
}


EXPERIENCE_PHRASES = {
    # Job-Room's structured experience field (the matcher treats it as required unless the text says "no experience needed")
    "MORE_THAN_1_YEAR": "More than 1 year of experience",
    "MORE_THAN_3_YEARS": "More than 3 years of experience",
}

LEVEL_ORDER =["NONE", "BASIC", "INTERMEDIATE", "PROFICIENT"]


def skill_level(skill: dict) -> str:
    """The higher of the spoken and written level (both are NONE/BASIC/INTERMEDIATE/PROFICIENT or null)."""
    levels = [(l or "").upper() for l in (skill.get("spokenLevel"), skill.get("writtenLevel"))]
    levels = [l for l in levels if l in LEVEL_ORDER]
    return max(levels, key=LEVEL_ORDER.index) if levels else ""


def language_skill_phrase(code: str, level: str) -> str:
    phrase = LEVEL_PHRASES.get(code, {}).get(level)
    return f"[Job-Room language field] {phrase}." if phrase else ""


def _pct(v) -> int | None:
    try:
        n = int(float(v))
    except (TypeError, ValueError):
        return None
    return n if 0 < n <= 100 else None


def parse_item(item: dict) -> Listing | None:
    ad = item.get("jobAdvertisement") or item
    ad_id = ad.get("id")
    content = ad.get("jobContent") or {}
    if not ad_id or not content:
        return None
    title, description = pick_description(content.get("jobDescriptions"))
    loc = content.get("location") or {}
    company = (content.get("company") or {}).get("name") or (content.get("displayCompany") or {}).get("name") or ""
    coords = loc.get("coordinates") or {}
    extra = []
    for skill in content.get("languageSkills") or []:
        code = (skill.get("languageIsoCode") or "").lower()[:2]  # "de-ch" -> "de"
        extra.append(language_skill_phrase(code, skill_level(skill)))
    for occ in content.get("occupations") or []:
        phrase = EXPERIENCE_PHRASES.get((occ.get("workExperience") or "").upper())
        if phrase:
            extra.append(f"[Job-Room experience field] {phrase}.")
            break
    extra = [e for e in extra if e]
    text = description + ("\n" + "\n".join(extra) if extra else "")
    pub = (ad.get("publication") or {}).get("startDate")
    city = " ".join(x for x in (loc.get("postalCode"), loc.get("city")) if x)
    try:
        lat = float(coords.get("lat")) if coords.get("lat") is not None else None
        lon = float(coords.get("lon")) if coords.get("lon") is not None else None
    except (TypeError, ValueError):
        lat = lon = None
    emp = content.get("employment") or {}
    extra = {k: v for k, v in {
        "short_employment": bool(emp.get("shortEmployment")) or None,
        "permanent": bool(emp.get("permanent")) or None,
        "immediately": bool(emp.get("immediately")) or None,
        "start_date": emp.get("startDate"),
        "end_date": emp.get("endDate"),
        "workload_min": _pct(emp.get("workloadPercentageMin")),
        "workload_max": _pct(emp.get("workloadPercentageMax")),
    }.items() if v}
    return Listing(
        source="jobroom", source_id=str(ad_id), title=title or "(no title)", company=company,
        location=city, canton=loc.get("cantonCode"), text=text, url=AD_URL.format(id=ad_id),
        posted=pub, lat=lat, lon=lon, expires=(ad.get("publication") or {}).get("endDate"), extra=extra,
    )


class JobRoom(Source):
    id = "jobroom"
    group = "portals"
    name = "Job-Room (government)"
    mode = "auto"
    homepage = "https://www.job-room.ch"
    note = "Official Swiss job site (SECO). Includes hotel, cleaning and kitchen jobs that must be reported there."

    def fetch(self, query: SearchQuery, known_ids: set[str]) -> list[Listing]:
        seen: set[str] = set()
        self.live_ids = set()  # every ad the searches listed, known ones too (not complete: newest 100 per search)
        per_search: list[list[Listing]] = []
        searches: list[tuple[list[str], list[dict]]] = []
        # Job-Room only serves the first PAGE_SIZE results of a search (page 1 answers 412), so each
        # entry-level occupation group gets its own search: the newest 100 ads of each group.
        searches += [([], [{"type": "CHISCO3", "value": c}]) for c in query.occupations]
        searches += [([kw] if kw else [], []) for kw in (query.keywords or ([] if query.occupations else [""]))]
        errors, ok = [], 0
        for kws, codes in searches:
            body = {"onlineSince": 30, "displayRestricted": False, "cantonCodes": query.cantons,
                    "keywords": kws, "professionCodes": codes, "communalCodes": []}
            try:
                r = self.post(SEARCH, params={"page": 0, "size": PAGE_SIZE, "sort": "date_desc"}, json=body,
                              headers={"Accept": "application/json"})
            except Exception as exc:  # noqa: BLE001 - one failed search must not lose the others
                errors.append(exc)
                continue
            ok += 1
            items = r.json()
            if isinstance(items, dict):  # tolerate a wrapped response
                items = items.get("content") or items.get("results") or []
            new = []
            group = codes[0]["value"] if codes else None   # the occupation group this search asked for (CH-ISCO-3)
            for item in items:
                lst = parse_item(item)
                if lst:
                    self.live_ids.add(lst.source_id)
                if lst and lst.source_id not in seen and lst.source_id not in known_ids:
                    seen.add(lst.source_id)
                    if group:
                        lst.extra["isco"] = group   # found under this group: 9xx = elementary work = entry-level evidence
                    new.append(lst)
            per_search.append(new)
        if errors and not ok:
            raise errors[0]
        # Take new ads in turn from every search, so one busy job group cannot use up the full-text budget.
        # Ads already stored are left alone (they already have their full text).
        order: list[Listing] = []
        for i in range(max((len(x) for x in per_search), default=0)):
            order += [x[i] for x in per_search if i < len(x)]
        out = []
        limit = min(MAX_DETAILS_PER_SCAN * (1 if known_ids else FIRST_SCAN_FACTOR), query.max_per_source)
        self.backlog = max(0, len(order) - limit)
        for lst in order[:limit]:
            try:
                full = parse_item(self.get(DETAIL.format(id=lst.source_id), headers={"Accept": "application/json"}).json())
            except Exception:  # noqa: BLE001 - keep the snippet if one ad cannot be read
                full = None
            if full and lst.extra.get("isco"):
                full.extra["isco"] = lst.extra["isco"]   # the detail answer does not say which search found it
            out.append(full or lst)
        return out
