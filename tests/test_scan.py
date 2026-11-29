from modules.jobs.models import Listing, init_db, list_listings, source_runs
from modules.jobs.scan import run_scan
from modules.jobs.sources import SearchQuery, Source
from modules.jobs.sources.assisted import assisted_sources
from modules.jobs.sources.html_site import harvest_links, parse_ad
from modules.jobs.sources.jobroom import parse_item


class Broken(Source):
    id, name, mode = "broken", "Broken site", "auto"

    def fetch(self, query, known_ids):
        raise ConnectionError("site down")


class Fake(Source):
    id, name, mode = "fake", "Fake site", "auto"

    def fetch(self, query, known_ids):
        return [
            Listing("fake", "a", "Kitchen helper", "Hotel X", "Zermatt", None,
                    "English speaking team. No experience needed.", "http://a"),
            Listing("fake", "b", "Koch", "Hotel Y", "Bern", None,
                    "Abgeschlossene Lehre als Koch EFZ, fliessend Deutsch.", "http://b"),
        ]


def test_scan_survives_broken_source(conn):
    init_db(conn)
    rep = run_scan(conn, [Broken(), Fake()], set(), SearchQuery(keywords=["x"]))
    assert rep.per_source["broken"]["error"].startswith("ConnectionError")
    assert rep.per_source["fake"]["count"] == 2
    assert rep.new == 2
    rows = {r["source_id"]: r for r in list_listings(conn)}
    assert rows["a"]["bucket"] == "good" and rows["a"]["canton"] == "VS"
    assert rows["b"]["bucket"] == "hidden" and rows["b"]["canton"] == "BE"
    assert source_runs(conn)["broken"]["error"]
    rep2 = run_scan(conn, [Fake()], set(), SearchQuery(keywords=["x"]))
    assert rep2.new == 0


def test_jobroom_parse_item_prefers_english_and_maps_language_field():
    item = {"jobAdvertisement": {
        "id": "abc-123",
        "jobContent": {
            "jobDescriptions": [
                {"languageIsoCode": "de", "title": "Küchenhilfe", "description": "<p>Lange deutsche Beschreibung hier und mehr Text</p>"},
                {"languageIsoCode": "en", "title": "Kitchen helper", "description": "<p>No experience needed.</p>"},
            ],
            "location": {"city": "Zermatt", "postalCode": "3920", "cantonCode": "VS", "coordinates": {"lat": "46.02", "lon": "7.75"}},
            "company": {"name": "Hotel Matterhorn"},
            "languageSkills": [{"languageIsoCode": "de", "spokenLevel": "PROFICIENT"}],
        },
        "publication": {"startDate": "2026-11-20"},
    }}
    lst = parse_item(item)
    assert lst.title == "Kitchen helper"
    assert lst.canton == "VS" and lst.lat == 46.02
    assert "fluent German required" in lst.text
    assert lst.url.endswith("/abc-123")


def test_harvest_and_parse_html_ad():
    page = ('<a href="/job/25967/Mecanicien-regleur-CNC-HF">CNC</a>'
            '<a href="/job/25966/Ordonnanceur-HFX">Ord</a><a href="/News/x">news</a>'
            '<a href="/job/25967/Mecanicien-regleur-CNC-HF">dup</a>')
    links = harvest_links(page, "https://www.proman-group.ch/", r"proman-group\.ch/job/\d+/")
    assert [u for u, _ in links] == ["https://www.proman-group.ch/job/25967/Mecanicien-regleur-CNC-HF",
                                     "https://www.proman-group.ch/job/25966/Ordonnanceur-HFX"]
    ad_html = ("<html><body><nav>menu</nav><main><h1>Aide de cuisine H/F</h1>"
               "<p>Lieu: Sion</p><p>Débutant accepté.</p></main><footer>foot</footer></body></html>")
    lst = parse_ad(ad_html, links[0][0], "25967", {"id": "proman", "name": "PROMAN"})
    assert lst.title == "Aide de cuisine H/F"
    assert lst.location == "Sion"
    assert "menu" not in lst.text and "Débutant accepté" in lst.text


def test_assisted_urls():
    src = {s.id: s for s in assisted_sources()}
    urls = src["jobsch"].search_urls(SearchQuery(keywords=["no experience"], cantons=["VS"]))
    assert urls == [("no experience in Valais", "https://www.jobs.ch/en/vacancies/?term=no+experience&location=Valais")]
    assert all(s.mode == "assisted" for s in src.values())


def test_proman_real_pages():
    """Trimmed real PROMAN pages saved on 2026-11-26, read with the settings in sites.json."""
    import json
    from pathlib import Path

    from modules.jobs.sources.html_site import CONFIG

    fix = Path(__file__).resolve().parent / "fixtures"
    cfg = next(c for c in json.loads(CONFIG.read_text(encoding="utf-8"))["sites"] if c["id"] == "proman")
    list_url = cfg["list_urls"][0]
    links = harvest_links((fix / "proman_list.html").read_text(encoding="utf-8"), list_url, cfg["link_pattern"])
    assert [u for u, _ in links] == ["https://www.proman-group.ch/job/25974/Educateur-de-la-petite-enfance-HF",
                                     "https://www.proman-group.ch/job/25971/Educateur-de-la-petite-enfance-HF",
                                     "https://www.proman-group.ch/job/25967/Mecanicien-regleur-CNC-HF"]
    import re
    assert re.search(cfg["id_pattern"], links[2][0]).group(1) == "25967"
    lst = parse_ad((fix / "proman_ad_25967.html").read_text(encoding="utf-8"), links[2][0], "25967", cfg)
    assert lst.title == "Mécanicien régleur CNC (H/F)"
    assert lst.location == "Genève"
    assert "Expérience confirmée" in lst.text and "Menu" not in lst.text


def test_valjob_is_switched_off():
    from modules.jobs.sources.html_site import load_site_configs

    assert "valjob" not in {c["id"] for c in load_site_configs()}
