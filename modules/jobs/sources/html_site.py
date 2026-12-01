"""Agency websites read like a person browsing: open the job list page(s), follow links to
job ads not seen before, read the ad text. Which pages and links to use is set per site in
sites.json, so a changed website usually needs only that file edited."""
from __future__ import annotations

import json
import re
from pathlib import Path
from urllib.parse import urljoin

from bs4 import BeautifulSoup

from modules.jobs.models import Listing
from modules.jobs.regions import resolve_place
from modules.jobs.sources import SearchQuery, Source, guess_group

CONFIG = Path(__file__).resolve().parent / "sites.json"
MAX_NEW_ADS_PER_SCAN = 60  # be gentle: at most this many ad pages per site per scan


def page_text(soup: BeautifulSoup) -> str:
    for tag in soup(["script", "style", "noscript", "nav", "footer", "header", "form", "svg"]):
        tag.decompose()
    main = soup.find("main") or soup.find("article") or soup.body or soup
    text = main.get_text("\n", strip=True)
    return re.sub(r"\n{3,}", "\n\n", text)


def harvest_links(html: str, base_url: str, link_pattern: str) -> list[tuple[str, str]]:
    """(absolute url, link text) for every link whose URL matches link_pattern, in page order, no repeats."""
    soup = BeautifulSoup(html, "html.parser")
    pat = re.compile(link_pattern)
    out, seen = [], set()
    for a in soup.find_all("a", href=True):
        url = urljoin(base_url, a["href"]).split("#")[0]
        m = pat.search(url)
        if m and url not in seen:
            seen.add(url)
            out.append((url, a.get_text(" ", strip=True)))
    return out


def parse_ad(html: str, url: str, source_id: str, cfg: dict) -> Listing:
    soup = BeautifulSoup(html, "html.parser")
    title_el = soup.select_one(cfg.get("title_selector") or "h1")
    title = title_el.get_text(" ", strip=True) if title_el else (soup.title.string.strip() if soup.title and soup.title.string else "(no title)")
    location = ""
    if cfg.get("location_selector"):
        el = soup.select_one(cfg["location_selector"])
        if el:
            for hidden in el.select(".sr-only, .visually-hidden"):  # screen-reader labels like "lieu"
                hidden.decompose()
        location = el.get_text(" ", strip=True) if el else ""
    text = page_text(soup)
    if not location:
        town, canton, _, _ = resolve_place(text[:1500])
        location = town or ""
    return Listing(source=cfg["id"], source_id=source_id, title=title, company=cfg.get("company", cfg["name"]),
                   location=location, canton=None, text=text[:20000], url=url)


class HtmlSite(Source):
    mode = "auto"
    live_complete = True   # the list page shows every ad that is online

    def __init__(self, cfg: dict) -> None:
        super().__init__()
        self.cfg = cfg
        self.id = cfg["id"]
        self.name = cfg["name"]
        self.group = guess_group(cfg)
        self.homepage = cfg["homepage"]
        self.note = cfg.get("note", "")
        self.min_interval = cfg.get("min_interval", 1.5)

    def fetch(self, query: SearchQuery, known_ids: set[str]) -> list[Listing]:
        cfg = self.cfg
        id_re = re.compile(cfg["id_pattern"])
        links: list[tuple[str, str]] = []
        for start in cfg["list_urls"]:
            r = self.get(start)
            links += harvest_links(r.text, start, cfg["link_pattern"])
        if not links:
            raise RuntimeError("No job links found on the list page; the site layout may have changed.")
        self.live_ids = {m.group(1) for url, _ in links if (m := id_re.search(url))}
        out = []
        self.backlog = 0
        for url, _text in links:
            m = id_re.search(url)
            if not m:
                continue
            sid = m.group(1)
            if sid in known_ids:
                continue
            r = self.get(url)
            out.append(parse_ad(r.text, url, sid, cfg))
            if len(out) >= MAX_NEW_ADS_PER_SCAN:
                self.backlog = sum(1 for u, _ in links if (mm := id_re.search(u)) and mm.group(1) not in known_ids) - len(out)
                break
        return out


def load_site_configs() -> list[dict]:
    return [c for c in json.loads(CONFIG.read_text(encoding="utf-8"))["sites"] if c.get("enabled", True)]


def html_sources() -> list[HtmlSite]:
    return [HtmlSite(c) for c in load_site_configs()]
