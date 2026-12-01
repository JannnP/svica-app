"""Housing sites the app opens for you. SVICA does not read these sites by itself: the 'Send flat to SVICA'
bookmark sends the ad you are looking at."""
from __future__ import annotations

from urllib.parse import quote_plus

SITES = [
    {"id": "flatfox", "name": "Flatfox", "url": "https://flatfox.ch/en/search/?query={loc}", "group": "main",
     "why": "Flats and some rooms, all of Switzerland. Easy to read, good filters."},
    {"id": "homegate", "name": "Homegate", "url": "https://www.homegate.ch/rent", "group": "main",
     "why": "The biggest portal. Most agency flats appear here first."},
    {"id": "immoscout", "name": "ImmoScout24", "url": "https://www.immoscout24.ch/en/real-estate/rent", "group": "main",
     "why": "Second biggest. Many flats are on both, so check the same flat only once."},
    {"id": "newhome", "name": "newhome", "url": "https://www.newhome.ch/en/rent", "group": "main",
     "why": "Flats from banks and agencies."},
    {"id": "wgzimmer", "name": "WGZimmer", "url": "https://www.wgzimmer.ch/en/", "group": "rooms",
     "why": "Rooms and shared flats. Fast: ads are gone in days. Many scams for rooms: never pay before a viewing."},
    {"id": "tutti", "name": "Tutti", "url": "https://www.tutti.ch/de/q/immobilien/", "group": "rooms",
     "why": "Classifieds with rooms and sublets. Classifieds attract many scams, so use with care."},
    {"id": "anibis", "name": "Anibis", "url": "https://www.anibis.ch/en/c/real-estate", "group": "rooms",
     "why": "Classifieds with flats and rooms. Same scam care as Tutti."},
    {"id": "comparis", "name": "Comparis", "url": "https://www.comparis.ch/immobilien/mieten", "group": "rooms",
     "why": "Search tool over other portals. Open it yourself: its robots.txt blocks apps from the ad pages."},
    {"id": "housinganywhere", "name": "HousingAnywhere", "url": "https://housinganywhere.com/s/Switzerland", "group": "short",
     "why": "Furnished rooms and flats for one to six months. Dearer, but it works from abroad."},
    {"id": "spotahome", "name": "Spotahome", "url": "https://www.spotahome.com/", "group": "short",
     "why": "Furnished stays booked online. Good for the first month while you look."},
    {"id": "facebook", "name": "Facebook groups", "url": "https://www.facebook.com/search/groups?q=Zimmer%20Wohnung%20Schweiz",
     "group": "short", "why": "Rooms and sublets from people. Cannot be sent with the bookmark, so copy the ad into Add flat."},
]

GROUP_TITLES = {"main": "Flats", "rooms": "Rooms and shared flats", "short": "Short stays and groups"}


def site_url(site: dict, place: str = "") -> str:
    return site["url"].format(loc=quote_plus(place)) if "{loc}" in site["url"] else site["url"]


def name_for(source: str) -> str:
    """Display name for a stored source ('flatfox' -> 'Flatfox'); other hosts are shown as they are."""
    for s in SITES:
        if s["id"] == source or s["id"].startswith(source) or source.startswith(s["id"]):
            return s["name"]
    return "Added by hand" if source == "manual" else source
