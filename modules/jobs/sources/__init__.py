"""Job sources. Each site is one small class; all return the common Listing format.

mode "auto"     -> the app fetches ads itself when you press Scan (only sites whose rules allow it)
mode "assisted" -> the app opens ready-made searches in your browser; you send ads back with the bookmark
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field

import requests

from modules.jobs.models import Listing

USER_AGENT = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) SVICA-personal-job-search/1.0"


@dataclass
class SearchQuery:
    keywords: list[str] = field(default_factory=list)   # words to search for
    cantons: list[str] = field(default_factory=list)    # empty = all of Switzerland
    max_per_source: int = 300
    occupations: list[str] = field(default_factory=list)  # Job-Room CH-ISCO-3 groups, e.g. "911" cleaners


# Scan menu groups: (id, title, one line). A source says which one it belongs to with `group`.
GROUPS = [
    ("portals", "Job portals", "Search many employers at once"),
    ("agencies", "Temp agencies", "Staffing agencies with many short jobs"),
    ("companies", "Specific companies", "One employer's own job page"),
]
DEFAULT_GROUP = "companies"


def guess_group(cfg: dict) -> str:
    """Group for a site config that has no explicit `group`: agencies say so in their company name."""
    explicit = cfg.get("group")
    if explicit:
        return explicit
    return "agencies" if "agency" in (cfg.get("company", "") + cfg.get("note", "")).lower() else DEFAULT_GROUP


class Source:
    id: str = ""
    group: str = DEFAULT_GROUP
    name: str = ""
    mode: str = "auto"
    homepage: str = ""
    note: str = ""
    min_interval: float = 1.0  # seconds between requests to the same site
    live_complete: bool = False  # True if live_ids lists every ad the site has online (a sitemap), not just the newest

    def __init__(self) -> None:
        self._last = 0.0
        self.live_ids: set[str] | None = None  # set by fetch(): ids online now, known ones included
        self.backlog = 0  # set by fetch(): new ads found but left for the next scan (the scan's cap was reached)
        self.session = requests.Session()
        self.session.headers.update({"User-Agent": USER_AGENT, "Accept-Language": "en,de;q=0.8,fr;q=0.6"})

    def _wait(self) -> None:
        delay = self.min_interval - (time.monotonic() - self._last)
        if delay > 0:
            time.sleep(delay)
        self._last = time.monotonic()

    def get(self, url: str, **kw) -> requests.Response:
        self._wait()
        r = self.session.get(url, timeout=25, **kw)
        r.raise_for_status()
        return r

    def post(self, url: str, **kw) -> requests.Response:
        self._wait()
        r = self.session.post(url, timeout=25, **kw)
        r.raise_for_status()
        return r

    def fetch(self, query: SearchQuery, known_ids: set[str]) -> list[Listing]:
        """Auto sources: return listings. known_ids lets a source skip ads it already has."""
        raise NotImplementedError

    def search_urls(self, query: SearchQuery) -> list[tuple[str, str]]:
        """Assisted sources: (label, url) pairs to open in the browser."""
        return []


def all_sources() -> list[Source]:
    from modules.jobs.sources.assisted import assisted_sources
    from modules.jobs.sources.html_site import html_sources
    from modules.jobs.sources.jobroom import JobRoom
    from modules.jobs.sources.sitemap_site import sitemap_sources

    return [JobRoom(), *html_sources(), *sitemap_sources(), *assisted_sources()]
