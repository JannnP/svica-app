"""Housing sources, and an honest status for each: is it read automatically, or do you open it and send the ads?

A source is read automatically ONLY when its rules were checked and allow it. On 2026-12-01 we checked robots.txt and
the terms of the sites below. No source passed, so every source is manual today. `evidence` says what was found, so the
page can show why. To switch a source to automatic: write an adapter (class AutoSource), add it to AUTO_SOURCES, and
update its entry here with the evidence that allows it."""
from __future__ import annotations

from urllib.parse import quote_plus

CHECKED = "2026-12-01"

SITES = [
    {"id": "flatfox", "name": "Flatfox", "url": "https://flatfox.ch/en/search/?query={loc}", "group": "main",
     "why": "Flats and some rooms, all of Switzerland.",
     "evidence": "A public JSON list works without a login and robots.txt allows search pages, but the terms (GTC 4.2) say any "
                 "use beyond the site itself and any re-use of ads is not permitted unless agreed with Flatfox. The list has "
                 "about 38,000 ads and no documented filter, so reading it all would also be heavy. Needs Flatfox's written OK."},
    {"id": "homegate", "name": "Homegate", "url": "https://www.homegate.ch/rent", "group": "main",
     "why": "The biggest portal.", "evidence": "Terms and robots.txt could not be read from here. Not read until someone reads them."},
    {"id": "immoscout", "name": "ImmoScout24", "url": "https://www.immoscout24.ch/en/real-estate/rent", "group": "main",
     "why": "Second biggest portal.", "evidence": "Terms and robots.txt could not be read from here."},
    {"id": "newhome", "name": "newhome", "url": "https://www.newhome.ch/en/rent", "group": "main",
     "why": "Flats from banks and agencies.",
     "evidence": "robots.txt allows search pages and lists a sitemap. Its terms page could not be read, so it stays manual."},
    {"id": "immobilier", "name": "immobilier.ch", "url": "https://www.immobilier.ch/en/rent", "group": "main",
     "why": "Flats in French-speaking Switzerland (Valais, Vaud, Geneva).",
     "evidence": "robots.txt allows listing pages and publishes sitemaps. Its terms limit the content to private use and bar "
                 "commercial reuse; they do not name automatic reading. The closest to allowed. Not built: the ad pages could "
                 "not be inspected from here."},
    {"id": "immostreet", "name": "ImmoStreet", "url": "https://www.immostreet.ch/", "group": "main",
     "why": "Another portal, mostly French-speaking Switzerland.", "evidence": "Could not be read from here."},
    {"id": "home", "name": "home.ch", "url": "https://www.home.ch/", "group": "main",
     "why": "Portal with many flats in Romandie.", "evidence": "Could not be read from here."},
    {"id": "wgzimmer", "name": "WGZimmer", "url": "https://www.wgzimmer.ch/en/", "group": "rooms",
     "why": "Rooms and shared flats. Ads are gone within days. Many scams for rooms.",
     "evidence": "robots.txt allows search pages and lists a sitemap. No terms page was found, so it stays manual."},
    {"id": "tutti", "name": "Tutti", "url": "https://www.tutti.ch/de/q/immobilien/", "group": "rooms",
     "why": "Classifieds with rooms and sublets. Classifieds attract many scams.", "evidence": "Could not be read from here."},
    {"id": "anibis", "name": "Anibis", "url": "https://www.anibis.ch/en/c/real-estate", "group": "rooms",
     "why": "Classifieds with flats and rooms.", "evidence": "Could not be read from here."},
    {"id": "ronorp", "name": "ronorp", "url": "https://www.ronorp.net/zurich/immobilien", "group": "rooms",
     "why": "Zurich classifieds with rooms and sublets.",
     "evidence": "robots.txt allows ad pages but blocks filtered and paged URLs. Its terms page was empty when read."},
    {"id": "comparis", "name": "Comparis", "url": "https://www.comparis.ch/immobilien/mieten", "group": "rooms",
     "why": "Search tool over other portals.",
     "evidence": "robots.txt blocks ad pages and its API, and its terms (section 8) forbid automatic reading such as crawling "
                 "and scraping. Never automatic."},
    {"id": "woko", "name": "WOKO", "url": "https://www.woko.ch/en", "group": "rooms",
     "why": "Student housing in Zurich. Only for students.", "evidence": "robots.txt has no limits. Terms were not found."},
    {"id": "students", "name": "students.ch", "url": "https://www.students.ch/", "group": "rooms",
     "why": "Student rooms. Only for students.", "evidence": "Blocks scripts in robots.txt and puts a bot check in front of the site."},
    {"id": "housinganywhere", "name": "HousingAnywhere", "url": "https://housinganywhere.com/s/Switzerland", "group": "short",
     "why": "Furnished rooms and flats for one to six months. Dearer, but it works from abroad.", "evidence": "Not checked."},
    {"id": "spotahome", "name": "Spotahome", "url": "https://www.spotahome.com/", "group": "short",
     "why": "Furnished stays booked online. Good for the first month.", "evidence": "Not checked."},
    {"id": "airbnb", "name": "Airbnb (monthly stays)", "url": "https://www.airbnb.com/s/Switzerland/homes", "group": "short",
     "why": "Apartments for a month or more. Filter by 'monthly stay'.", "evidence": "Not checked."},
    {"id": "facebook", "name": "Facebook groups", "url": "https://www.facebook.com/search/groups?q=Zimmer%20Wohnung%20Schweiz",
     "group": "short", "why": "Rooms and sublets from people. Copy the ad into Add flat.",
     "evidence": "No API and a login is needed. Automatic reading would break Facebook's rules."},
]
for _s in SITES:
    _s["mode"] = "manual"

GROUP_TITLES = {"main": "Flats", "rooms": "Rooms and shared flats", "short": "Short stays and groups"}


class AutoSource:
    """A source the app may read by itself. Only add one when its terms and robots.txt allow it (see the module note)."""
    id = ""     # must equal the stored source of its ads: the host without its ending ("flatfox" for flatfox.ch)
    name = ""

    def fetch(self, filters) -> list[dict]:  # noqa: ANN001
        """Return ads as dicts: title, url, text, location (and optionally overrides)."""
        raise NotImplementedError


AUTO_SOURCES: list[AutoSource] = []


def modes() -> dict[str, list[dict]]:
    auto_ids = {s.id for s in AUTO_SOURCES}
    rows = [{**s, "mode": "auto" if s["id"] in auto_ids else "manual"} for s in SITES]
    return {"auto": [r for r in rows if r["mode"] == "auto"], "manual": [r for r in rows if r["mode"] == "manual"]}


def site_url(site: dict, place: str = "") -> str:
    return site["url"].format(loc=quote_plus(place)) if "{loc}" in site["url"] else site["url"]


def name_for(source: str) -> str:
    """Display name for a stored source ('flatfox' -> 'Flatfox'); other hosts are shown as they are."""
    for s in SITES:
        if s["id"] == source or s["id"].startswith(source) or source.startswith(s["id"]):
            return s["name"]
    return "Added by hand" if source == "manual" else source
