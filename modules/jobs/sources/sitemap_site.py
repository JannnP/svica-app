"""Employer and agency job sites that publish a job sitemap (the list of ad addresses they give to
Google) and describe each ad with schema.org JobPosting data (also for Google Jobs).

How a scan reads one of these sites, gently:
1. read robots.txt and follow it (skipped addresses, Crawl-delay);
2. read the job sitemap(s): only addresses, no ad text yet (kept in memory for a few hours);
3. guess each ad's title from its address and skip skilled titles straight away (manager, Fachmann,
   Elektriker... from rules/titles.json), since the matcher would hide those ads anyway;
4. read at most `max_new_per_scan` NEW ads, entry-level titles first (Crew Member, Verkäufer/in,
   Mitarbeiter Logistik, ...). The rest come in the next scans.

Which sites and addresses are used is set in sites.json under "sitemap_sites".
"""
from __future__ import annotations

import html
import json
import re
import time
import unicodedata
from datetime import datetime
from functools import lru_cache
from urllib.parse import unquote, urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests
from bs4 import BeautifulSoup

from modules.jobs.facts import salary_from_jsonld
from modules.jobs.models import Listing
from modules.jobs.regions import CANTONS, resolve_place
from modules.jobs.sources import USER_AGENT, SearchQuery, Source, guess_group
from modules.jobs.sources.html_site import CONFIG, page_text, parse_ad

FIRST_SCAN_ADS = 150  # ad pages read on a site's first scan (and the backlog of a site with thousands of ads)
MAX_NEW_ADS_PER_SCAN = 40     # default ad pages per site per scan (sites.json can change it)
SITEMAP_CACHE_SECONDS = 6 * 3600
_SITEMAP_CACHE: dict[str, tuple[float, list[tuple[str, str]]]] = {}
_REJECTED: dict[str, set[str]] = {}   # site id -> ad ids read once and dropped by "skip_text" (not read again this run)

LOC = re.compile(r"<loc>\s*(.*?)\s*</loc>", re.S | re.I)
URL_BLOCK = re.compile(r"<(url|sitemap)>(.*?)</\1>", re.S | re.I)
LASTMOD = re.compile(r"<lastmod>\s*(.*?)\s*</lastmod>", re.S | re.I)


# ---------------------------------------------------------------- titles guessed from addresses

def fold(text: str) -> str:
    """Lower case without accents: 'Küchenhilfe' -> 'kuchenhilfe'."""
    text = (text or "").replace("ß", "ss").replace("ẞ", "ss")
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()


def slug_title(url: str, id_pattern: str) -> str:
    """The words in an ad's address, e.g. '.../crew-member/job/P8-1' -> 'crew member job'.
    The ad id itself is left out."""
    path = unquote(urlparse(url).path)
    m = re.search(id_pattern, url)
    if m:
        path = path.replace(m.group(1), " ")
    return re.sub(r"\s+", " ", re.sub(r"[-_/+%.,()]+", " ", path)).strip()


def _variants(text: str) -> list[str]:
    """Addresses write ä as 'a' (Adecco, Migros) or 'ae' (Randstad, Lidl); try both."""
    f = fold(text)
    return [f, f.replace("ae", "a").replace("oe", "o").replace("ue", "u")]


@lru_cache(maxsize=1)
def _title_patterns() -> tuple[list[re.Pattern], list[re.Pattern]]:
    """The matcher's own title rules, made accent-free so they work on addresses."""
    from modules.jobs.matcher import load_rules

    rules = load_rules()
    comp = lambda pats: [re.compile(fold(p.pattern), re.I) for p in pats]
    entry = [p for pats in rules["entry"].values() for p in comp(pats)]
    return comp(rules["skilled"]), entry


def classify_title(title: str, keywords: list[str] | None = None) -> str:
    """'skilled' (skip), 'entry' (read first) or 'other'. Skilled wins, as in the matcher."""
    skilled, entry = _title_patterns()
    texts = _variants(title)
    if any(p.search(t) for p in skilled for t in texts):
        return "skilled"
    if any(p.search(t) for p in entry for t in texts):
        return "entry"
    for kw in keywords or []:
        k = _variants(kw)
        if any(kv and kv in t for kv in k for t in texts):
            return "entry"
    return "other"


# ---------------------------------------------------------------- sitemaps

def parse_sitemap(xml: str, base_url: str) -> tuple[str, list[tuple[str, str]]]:
    """('index' or 'urls', [(absolute address, lastmod)])."""
    kind = "index" if re.search(r"<sitemapindex", xml[:2000], re.I) else "urls"
    out = []
    for _tag, block in URL_BLOCK.findall(xml):
        loc = LOC.search(block)
        if not loc:
            continue
        mod = LASTMOD.search(block)
        out.append((urljoin(base_url, html.unescape(loc.group(1))), mod.group(1) if mod else ""))
    return kind, out


# ---------------------------------------------------------------- ad pages

def _html_to_text(fragment: str) -> str:
    if re.search(r"&(?:lt|#60|#x3c);", fragment or "", re.I):  # escaped twice (Adecco)
        fragment = html.unescape(fragment)
    soup = BeautifulSoup(fragment or "", "html.parser")
    for br in soup.find_all("br"):
        br.replace_with("\n")
    text = soup.get_text("\n", strip=True).replace("﻿", "")
    return re.sub(r"\n{3,}", "\n\n", text)


def _json_blocks(soup: BeautifulSoup) -> list[dict]:
    out = []
    for tag in soup.find_all("script", type=re.compile("ld\\+json", re.I)):
        raw = tag.string or tag.get_text() or ""
        for attempt in (raw, re.sub(r",\s*([}\]])", r"\1", raw)):  # Manpower leaves trailing commas
            try:
                data = json.loads(attempt, strict=False)
                break
            except ValueError:
                data = None
        if data is None:
            continue
        items = data if isinstance(data, list) else data.get("@graph", [data]) if isinstance(data, dict) else []
        out += [i for i in items if isinstance(i, dict)]
    return out


def _job_posting(soup: BeautifulSoup) -> dict | None:
    for item in _json_blocks(soup):
        t = item.get("@type")
        if t == "JobPosting" or (isinstance(t, list) and "JobPosting" in t):
            return item
    return None


CANTON_ALIASES = {  # other-language canton names seen in ads (folded)
    "zurich": "ZH", "berne": "BE", "lucerne": "LU", "schwytz": "SZ", "glaris": "GL", "zoug": "ZG",
    "freiburg": "FR", "soleure": "SO", "schaffhouse": "SH", "st. gall": "SG", "saint-gall": "SG",
    "graubunden": "GR", "grisons": "GR", "grigioni": "GR", "argovie": "AG", "thurgovie": "TG", "tessin": "TI",
    "waadt": "VD", "wallis": "VS", "neuenburg": "NE", "genf": "GE", "geneve": "GE", "ginevra": "GE",
}


# Swiss postcode starts that lie in one canton only (3 digits checked before 2). Starts shared by
# several cantons are left out on purpose: no canton is better than a wrong one.
PLZ_CANTON = {
    **dict.fromkeys(["10", "11", "13", "126", "127", "140"], "VD"),
    **dict.fromkeys(["120", "121", "122", "123", "124", "125"], "GE"),
    **dict.fromkeys(["163", "17"], "FR"), "19": "VS", "39": "VS",
    **dict.fromkeys(["20", "21", "22", "24"], "NE"), **dict.fromkeys(["28", "29"], "JU"),
    **dict.fromkeys(["250", "251", "255", "256", "26", "30", "31", "33", "34", "35", "36", "37", "38", "490"], "BE"),
    "40": "BS", "44": "BL", **dict.fromkeys(["45", "471"], "SO"),
    **dict.fromkeys(["431", "480", "50", "51", "52", "53", "54", "55", "56", "57"], "AG"),
    **dict.fromkeys(["600", "601", "602", "603", "61", "62"], "LU"),
    **dict.fromkeys(["630", "631", "633", "634"], "ZG"), **dict.fromkeys(["641", "643", "644"], "SZ"),
    **dict.fromkeys(["646", "647", "648", "649"], "UR"),
    **dict.fromkeys(["65", "66", "67", "68", "69"], "TI"),
    **dict.fromkeys(["70", "71", "72", "73", "74", "75"], "GR"),
    **dict.fromkeys(["80", "81", "83", "84", "860", "861", "862", "863", "890", "891"], "ZH"),
    **dict.fromkeys(["820", "821", "822"], "SH"), "875": "GL",
    **dict.fromkeys(["900", "901", "920", "923", "930", "940", "950", "96"], "SG"),
    "905": "AI", "910": "AR", **dict.fromkeys(["922", "932"], "TG"),
}


def plz_canton(text: str) -> str | None:
    """Canton from a Swiss postcode in the text ('7302 Landquart' -> 'GR'), when the postcode says it clearly."""
    m = re.search(r"\b([1-9]\d{3})\b", text or "")
    if not m:
        return None
    return PLZ_CANTON.get(m.group(1)[:3]) or PLZ_CANTON.get(m.group(1)[:2])


def place_canton(location: str, region: str) -> str | None:
    """The town first (the app's town list), then the postcode, then the ad's region field
    (which some sites fill with their branch's canton or a municipality)."""
    return resolve_place(location)[1] or plz_canton(location) or _canton(region)


def _canton(region: str) -> str | None:
    """A canton code from 'ZH', 'Sankt Gallen', 'Wallis' or a cut-off name such as Coop's 'Glar' / 'Züri'."""
    if not region:
        return None
    if region.strip().upper() in CANTONS:
        return region.strip().upper()
    f = re.sub(r"\bsankt\b|\bsaint\b", "st.", fold(region)).strip()
    names = {fold(c["name"]): code for code, c in CANTONS.items()} | CANTON_ALIASES
    if f in names:
        return names[f]
    if len(f) >= 4:  # unique start of a name
        hits = {code for name, code in names.items() if name.startswith(f)}
        if len(hits) == 1:
            return hits.pop()
    return None


def _str(v) -> str:
    if isinstance(v, dict):
        v = v.get("name") or v.get("value") or ""
    return v if isinstance(v, str) else ""


def listing_from_posting(posting: dict, url: str, source_id: str, cfg: dict) -> Listing:
    title = html.unescape(_str(posting.get("title"))).strip() or "(no title)"
    parts = [_html_to_text(_str(posting.get("description")))]
    for key in ("responsibilities", "qualifications", "skills", "experienceRequirements", "educationRequirements"):
        extra = _html_to_text(_str(posting.get(key)))
        if extra and extra not in parts[0]:
            parts.append(extra)
    locs = posting.get("jobLocation") or {}
    loc = (locs[0] if locs else {}) if isinstance(locs, list) else locs
    addr = loc.get("address") or {} if isinstance(loc, dict) else {}
    if isinstance(addr, str):
        addr = {"addressLocality": addr}
    town = (addr.get("addressLocality") or "").strip()
    if town.isupper():  # "GLAND" -> "Gland"
        town = town.title()
    location = " ".join(x for x in (addr.get("postalCode"), town) if x)
    geo = loc.get("geo") or {} if isinstance(loc, dict) else {}
    try:
        lat = float(geo["latitude"]) if geo.get("latitude") not in (None, "") else None
        lon = float(geo["longitude"]) if geo.get("longitude") not in (None, "") else None
    except (TypeError, ValueError, KeyError):
        lat = lon = None
    company = html.unescape(_str(posting.get("hiringOrganization"))).strip() or cfg.get("company", cfg["name"])
    # Town, then postcode, then addressRegion (Manpower puts a municipality there, Coop a cut-off canton name).
    canton = place_canton(location, addr.get("addressRegion") or "")
    extra = {k: v for k, v in {
        "salary": salary_from_jsonld(posting.get("baseSalary")),
        "employment_type": ",".join(map(str, posting["employmentType"])) if isinstance(posting.get("employmentType"), list)
        else _str(posting.get("employmentType")),
        "start_date": (iso_date(_str(posting.get("jobStartDate"))) or "")[:10] or None,
    }.items() if v}
    return Listing(source=cfg["id"], source_id=source_id, title=title, company=company, location=location,
                   canton=canton, text="\n\n".join(p for p in parts if p)[:20000], extra=extra,
                   url=url, posted=iso_date(_str(posting.get("datePosted"))), lat=lat, lon=lon,
                   expires=iso_date(_str(posting.get("validThrough"))))


def iso_date(value: str) -> str | None:
    """'2026-11-27T15:32:20+0000', '20261127T082808' or 'Fri Nov 20 00:00:00 UTC 2026' -> '2026-11-27...'."""
    value = (value or "").strip()
    m = re.match(r"^(\d{4})(\d{2})(\d{2})(?:T(\d{2})(\d{2})(\d{2}))?", value)
    if m:
        d = f"{m[1]}-{m[2]}-{m[3]}"
        return f"{d}T{m[4]}:{m[5]}:{m[6]}" if m[4] else d
    try:
        return datetime.strptime(value, "%a %b %d %H:%M:%S %Z %Y").date().isoformat()
    except ValueError:
        return value or None


def _microdata(soup: BeautifulSoup, url: str, source_id: str, cfg: dict) -> Listing | None:
    """Pages marked up with itemprop="title" / "description" (Coop's SAP career site)."""
    def prop(name):
        el = soup.find(attrs={"itemprop": name})
        if not el:
            return ""
        return (el.get("content") or el.get_text("\n", strip=True) or "").strip()

    title, desc_el = prop("title"), soup.find(attrs={"itemprop": "description"})
    if not title or not desc_el:
        return None
    for br in desc_el.find_all("br"):
        br.replace_with("\n")
    text = re.sub(r"\n{3,}", "\n\n", desc_el.get_text("\n", strip=True))
    location = " ".join(x for x in (prop("postalCode"), prop("addressLocality")) if x)
    company = prop("hiringOrganization") or cfg.get("company", cfg["name"])
    return Listing(source=cfg["id"], source_id=source_id, title=title, company=company.splitlines()[0],
                   location=location, canton=place_canton(location, prop("addressRegion")), text=text[:20000], url=url,
                   posted=iso_date(prop("datePosted")))


def parse_job_page(page: str, url: str, source_id: str, cfg: dict) -> Listing:
    """JobPosting data first, then itemprop markup, then the page's visible text."""
    soup = BeautifulSoup(page, "html.parser")
    posting = _job_posting(soup)
    lst = None
    if posting:
        lst = listing_from_posting(posting, url, source_id, cfg)
    if lst is None or len(lst.text) < 150:
        lst = _microdata(soup, url, source_id, cfg) or lst
    # The ad text on the page itself: a chosen part of it (sites.json "text_selector") or the main text.
    body = None
    if cfg.get("text_selector"):
        el = BeautifulSoup(page, "html.parser").select_one(cfg["text_selector"])
        if el:
            for br in el.find_all("br"):
                br.replace_with("\n")
            body = re.sub(r"\n{3,}", "\n\n", el.get_text("\n", strip=True))
    if lst is None:
        lst = parse_ad(page, url, source_id, cfg)
        lst.text = drop_page_furniture(body or lst.text)[:20000]
    else:
        if body is None and len(lst.text) < 800:
            body = page_text(BeautifulSoup(page, "html.parser"))
        # Some sites (Migros) give Google only a teaser; the requirements are on the page.
        if body:
            body = drop_page_furniture(body)
        if body and len(body) > 2 * len(lst.text):
            lst.text = (body if lst.text[:80] in body else f"{lst.text}\n\n{body}")[:20000]
    if lst.language is None and len(lst.text) < 500:  # too little text to tell the ad's language
        lst.language = short_ad_language(soup, lst)
    return lst


# Share buttons and similar page parts. "WhatsApp" there would wrongly look like a scam sign.
FURNITURE = re.compile(r"^(?:teilen|share|partager|condividi|link kopieren|copy link|copier le lien|e-?mail|linkedin|"
                       r"xing|whats ?app|facebook|twitter|x|instagram|telegram|drucken|print|imprimer|"
                       r"jetzt bewerben ?»?|apply now|postuler|route berechnen|"
                       r"(?:mit|per|via) whats ?app bewerben|apply (?:with|via) whats ?app|postuler (?:avec|via|par) whats ?app)$",
                       re.I)


def drop_page_furniture(text: str) -> str:
    return "\n".join(line for line in text.splitlines() if not FURNITURE.match(line.strip()))


def short_ad_language(soup: BeautifulSoup, lst: Listing) -> str | None:
    """For ads with only a few lines: the main language of the ad's canton, else the page's language."""
    canton = lst.canton or resolve_place(lst.location)[1]
    lang = CANTONS.get(canton or "", {}).get("lang")
    if lang in ("de", "fr", "it"):
        return lang
    page_lang = (soup.html.get("lang") or "")[:2].lower() if soup.html else ""
    return page_lang if page_lang in ("de", "fr", "it", "en") else None


# ---------------------------------------------------------------- the source

class SitemapSite(Source):
    mode = "auto"
    live_complete = True   # the sitemap lists every ad that is online

    def __init__(self, cfg: dict) -> None:
        super().__init__()
        self.cfg = cfg
        self.id = cfg["id"]
        self.name = cfg["name"]
        self.group = guess_group(cfg)
        self.homepage = cfg["homepage"]
        self.note = cfg.get("note", "")
        self.min_interval = cfg.get("min_interval", 1.0)
        self.robots: RobotFileParser | None = None

    # robots.txt ------------------------------------------------------------------
    def _load_robots(self) -> None:
        if self.robots is not None:
            return
        rp = RobotFileParser()
        home = urlparse(self.cfg["sitemaps"][0])
        try:
            r = self.session.get(f"{home.scheme}://{home.netloc}/robots.txt", timeout=25)
            rp.parse(r.text.splitlines() if r.status_code == 200 else [])
        except requests.RequestException:
            rp.parse([])
        delay = rp.crawl_delay(USER_AGENT) or rp.crawl_delay("*")
        if delay:
            self.min_interval = max(self.min_interval, float(delay))
        self.robots = rp

    def allowed(self, url: str) -> bool:
        self._load_robots()
        return self.robots.can_fetch(USER_AGENT, url)

    # sitemaps --------------------------------------------------------------------
    def get_big(self, url: str) -> requests.Response:
        """Sitemaps can be several MB (Manpower): longer timeout, one retry."""
        for attempt in (1, 2):
            self._wait()
            try:
                r = self.session.get(url, timeout=90)
                r.raise_for_status()
                return r
            except (requests.ConnectionError, requests.Timeout):
                if attempt == 2:
                    raise
        raise AssertionError("unreachable")

    def ad_addresses(self) -> list[tuple[str, str]]:
        """Every ad address in the site's job sitemap(s): [(url, lastmod)], cached for a few hours."""
        cached = _SITEMAP_CACHE.get(self.id)
        if cached and time.time() - cached[0] < SITEMAP_CACHE_SECONDS:
            return cached[1]
        self._load_robots()  # for its Crawl-delay
        cfg = self.cfg
        link = re.compile(cfg["link_pattern"])
        child = re.compile(cfg.get("sitemap_filter") or ".")
        todo, done, out, seen = list(cfg["sitemaps"]), set(), [], set()
        while todo and len(done) < cfg.get("max_sitemaps", 80):
            sm = todo.pop(0)
            if sm in done:
                continue
            done.add(sm)
            kind, entries = parse_sitemap(self.get_big(sm).text, sm)
            if kind == "index":
                todo += [u for u, _ in entries if child.search(u)]
                continue
            for u, mod in entries:
                if link.search(u) and u not in seen:
                    seen.add(u)
                    out.append((u, mod))
        if not out:
            raise RuntimeError("No job addresses found in the sitemap; the site may have changed.")
        _SITEMAP_CACHE[self.id] = (time.time(), out)
        return out

    def plan(self, query: SearchQuery, known_ids: set[str]) -> list[tuple[str, str, str]]:
        """New ads worth reading, best first: [(url, ad id, guessed title)]. Skilled titles are left out."""
        id_re = re.compile(self.cfg["id_pattern"])
        picked: dict[str, tuple[int, str, str, str]] = {}
        addresses = self.ad_addresses()
        self.live_ids = {m.group(1) for url, _ in addresses if (m := id_re.search(url))}
        for url, mod in addresses:
            m = id_re.search(url)
            if not m or m.group(1) in known_ids or m.group(1) in picked or m.group(1) in _REJECTED.get(self.id, ()):
                continue
            guess = slug_title(url, self.cfg["id_pattern"])
            kind = classify_title(guess, [*query.keywords, *self.cfg.get("entry_words", [])])
            if kind == "skilled" or (kind != "entry" and self.cfg.get("only_entry_titles")):
                continue
            picked[m.group(1)] = (0 if kind == "entry" else 1, mod, url, guess)
        ranked = sorted(picked.items(), key=lambda kv: (kv[1][0], _neg(kv[1][1])))
        return [(url, sid, guess) for sid, (_, _, url, guess) in ranked]

    def fetch(self, query: SearchQuery, known_ids: set[str]) -> list[Listing]:
        budget = self.cfg.get("max_new_per_scan")
        if budget is None:   # no limit set: 150 a scan while the site is still being worked off (fewer than 150 ads stored), then 40
            budget = FIRST_SCAN_ADS if len(known_ids) < FIRST_SCAN_ADS else MAX_NEW_ADS_PER_SCAN
        budget = min(budget, query.max_per_source)
        wanted = set(query.cantons or [])
        out, failures = [], 0
        self.backlog = 0
        todo = self.plan(query, known_ids)
        for i, (url, sid, guess) in enumerate(todo):
            if len(out) >= budget:
                self.backlog = len(todo) - i
                break
            if not self.allowed(url):
                continue
            if wanted:  # skip ads whose address names a town in another canton
                _, canton, _, _ = resolve_place(guess)
                if canton and canton not in wanted:
                    continue
            try:
                lst = parse_job_page(self.get(url).text, url, sid, self.cfg)
            except requests.HTTPError:  # ad taken down since the sitemap was made
                failures += 1
                continue
            if wanted and lst.canton and lst.canton not in wanted:
                continue
            skip = self.cfg.get("skip_text")  # regex: ads whose text matches are not Swiss jobs (e.g. a German postcode)
            if skip and re.search(skip, lst.text):
                _REJECTED.setdefault(self.id, set()).add(sid)
                continue
            out.append(lst)
        if failures and not out:
            raise RuntimeError(f"Could not read any of {failures} ad pages; the site may have changed.")
        return out


def _neg(lastmod: str) -> str:
    """Sort key putting the newest lastmod first (ISO dates sort as text)."""
    return "".join(chr(0x10FFFF - ord(c)) for c in lastmod) if lastmod else "\U0010ffff"


def load_sitemap_configs() -> list[dict]:
    data = json.loads(CONFIG.read_text(encoding="utf-8"))
    return [c for c in data.get("sitemap_sites", []) if c.get("enabled", True)]


def sitemap_sources() -> list[SitemapSite]:
    return [SitemapSite(c) for c in load_sitemap_configs()]
