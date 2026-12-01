"""Sitemap job sites (McDonald's, Lidl, Coop, Migros, Randstad, Manpower). Fixtures are trimmed real pages
saved on 2026-11-29; no network is used."""
import json
from pathlib import Path

import pytest

from modules.jobs.matcher import score
from modules.jobs.scan import store_listings
from modules.jobs.sources import SearchQuery, all_sources
from modules.jobs.sources.html_site import CONFIG
from modules.jobs.sources.sitemap_site import (SitemapSite, _canton, classify_title, iso_date, load_sitemap_configs,
                                               parse_job_page, parse_sitemap, slug_title)

FIX = Path(__file__).resolve().parent / "fixtures"


def cfg(site_id: str) -> dict:
    return next(c for c in json.loads(CONFIG.read_text(encoding="utf-8"))["sitemap_sites"] if c["id"] == site_id)


def page(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def test_sites_are_registered_and_valid():
    ids = {s.id for s in all_sources() if s.mode == "auto"}
    assert {"jobroom", "proman", "mcdonalds", "lidl", "coop", "migros", "randstad", "manpower"} <= ids
    assisted = {s.id for s in all_sources() if s.mode == "assisted"}
    assert {"adecco", "agrarjobs"} <= assisted
    import re
    for c in load_sitemap_configs():
        re.compile(c["link_pattern"]), re.compile(c["id_pattern"])
        assert c["sitemaps"] and c["note"]


def test_sitemap_index_and_relative_addresses():
    index = ('<?xml version="1.0"?><sitemapindex><sitemap><loc>sitemap-jobs.xml</loc>'
             '<lastmod>2026-11-28</lastmod></sitemap></sitemapindex>')
    assert parse_sitemap(index, "https://team.lidl.ch/sitemap.xml") == (
        "index", [("https://team.lidl.ch/sitemap-jobs.xml", "2026-11-28")])
    urls = ("<urlset><url><loc>https://jobs.coop.ch/Coop/job/Sembrancher-Stage-d&apos;orientation-Vala/1414724133/"
            "</loc></url></urlset>")
    kind, entries = parse_sitemap(urls, "https://jobs.coop.ch/sitemap.xml")
    assert kind == "urls" and entries[0][0].endswith("Stage-d'orientation-Vala/1414724133/")


def test_titles_from_addresses_skip_skilled_jobs():
    c = cfg("manpower")
    url = "https://www.manpower.ch/de/job/region-bern/automatisierungstechniker-in-a-100-/630123"
    assert "630123" not in slug_title(url, c["id_pattern"])
    assert classify_title("de job lupfig kommissionierer 100 fur den tagesbetrieb m w d") == "entry"
    assert classify_title("crew member job") == "entry"
    assert classify_title("jobs projektleiterin elektro 100 zurich") == "skilled"
    # umlauts written as 'ae' in addresses still match the rules
    assert classify_title("jobs mitarbeiterin kuechenhilfe bern") == "entry"
    assert classify_title("something unusual", ["Quereinstieg"]) == "other"
    assert classify_title("quereinstieg verkauf", ["Quereinstieg"]) == "entry"


def test_plan_reads_entry_level_titles_first_and_skips_known(monkeypatch):
    site = SitemapSite(cfg("randstad"))
    addrs = [
        ("https://www.randstad.ch/jobs/projektleiter-elektro_zuerich_11111111-1111-1111-1111-111111111111/", "2026-11-28"),
        ("https://www.randstad.ch/jobs/mitarbeiterin-empfang_bern_22222222-2222-2222-2222-222222222222/", "2026-11-28"),
        ("https://www.randstad.ch/jobs/produktionsmitarbeiter_baden_33333333-3333-3333-3333-333333333333/", "2026-11-20"),
        ("https://www.randstad.ch/jobs/lagermitarbeiter_olten_44444444-4444-4444-4444-444444444444/", "2026-11-27"),
    ]
    monkeypatch.setattr(site, "ad_addresses", lambda: addrs)
    plan = site.plan(SearchQuery(), {"44444444-4444-4444-4444-444444444444"})
    assert [sid[:1] for _, sid, _ in plan] == ["3", "2"]  # skilled left out, known left out, entry first


def test_only_entry_titles_option(monkeypatch):
    site = SitemapSite(cfg("coop"))
    addrs = [("https://jobs.coop.ch/Coop/job/Bern-Mitarbeiterin-Empfang-Bern/1/", ""),
             ("https://jobs.coop.ch/Coop/job/Chur-Quereinstieg-Mitarbeiterin-Fleisch-und-Fisch-Grau/2/", "")]
    monkeypatch.setattr(site, "ad_addresses", lambda: addrs)
    assert [sid for _, sid, _ in site.plan(SearchQuery(), set())] == ["2"]


def test_mcdonalds_english_ad_is_a_good_match():
    url = "https://jobs.mcdonalds.ch/crew-member/job/P8-317976-1"
    lst = parse_job_page(page("mcdonalds_ad.html"), url, "P8-317976-1", cfg("mcdonalds"))
    assert lst.title == "Crew Member"
    assert lst.company == "McDonald's - Switzerland"
    assert lst.location == "1196 Gland" and lst.canton == "VD"
    assert lst.posted.startswith("2026-07-27")
    assert "Company Introduction" in lst.text and "<p>" not in lst.text
    assert score(lst, set()).bucket == "good"


def test_manpower_broken_json_ld_and_town_over_branch_canton():
    url = "https://www.manpower.ch/de/job/region-bern/automatisierungstechniker-in-a-100-/630123"
    lst = parse_job_page(page("manpower_ad.html"), url, "630123", cfg("manpower"))
    assert lst.title == "Automatisierungstechniker: in (a) 100%"
    assert lst.posted == "2026-09-21T07:32:21"
    assert lst.canton == "BE" and len(lst.text) > 500
    assert score(lst, set()).bucket == "hidden"


def test_coop_page_with_only_the_fact_box():
    url = "https://jobs.coop.ch/Coop_Restaurant/job/Biel-Quereinstieg-Koch-K%C3%B6chin-in-der-Systemgastronomie-%28fmd%29-Bern/1459209233/"
    lst = parse_job_page(page("coop_ad.html"), url, "1459209233", cfg("coop"))
    assert lst.title.startswith("Quereinstieg - Koch")
    assert "Pensum" in lst.text and "Cookies" not in lst.text
    assert lst.language == "de"  # too little text to detect; the canton (Bern -> bilingual) falls back to the page
    res = score(lst, set())
    assert res.ad_language == "de" and res.bucket != "good"  # never taken for an English ad


def test_migros_teaser_is_completed_from_the_page_and_share_buttons_dropped():
    url = ("https://jobs.migros.ch/de/unsere-unternehmen/job/genossenschaft-migros-zurich/"
           "verkauferin-fleisch-fischtheke/acb0e332-e5af-45db-9529-65c7992918fa")
    lst = parse_job_page(page("migros_ad.html"), url, "acb0e332-e5af-45db-9529-65c7992918fa", cfg("migros"))
    assert lst.location == "8001 Zürich" and lst.canton == "ZH"
    assert "Was Sie mitbringen" in lst.text and "Mind. 1 Jahr Berufserfahrung" in lst.text
    assert "WhatsApp" not in lst.text
    res = score(lst, set())
    assert res.bucket == "hidden" and not res.scam_flags


@pytest.mark.parametrize("value,code", [("Glar", "GL"), ("Züri", "ZH"), ("Sankt Gallen", "SG"), ("Wallis", "VS"),
                                        ("Zh", "ZH"), ("Base", None), ("", None)])
def test_canton_names(value, code):
    assert _canton(value) == code


def test_iso_dates():
    assert iso_date("20261127T082808") == "2026-11-27T08:28:08"
    assert iso_date("Fri Nov 20 00:00:00 UTC 2026") == "2026-11-20"
    assert iso_date("2026-11-27T15:32:20+0000") == "2026-11-27T15:32:20+0000"


def test_fetch_follows_robots_and_budget(monkeypatch):
    site = SitemapSite(cfg("lidl") | {"max_new_per_scan": 1})
    plan = [("https://team.lidl.ch/de/jobs/a-1", "1", "a"), ("https://team.lidl.ch/de/jobs/b-2", "2", "b"),
            ("https://team.lidl.ch/de/jobs/c-3", "3", "c")]
    monkeypatch.setattr(site, "plan", lambda q, k: plan)
    monkeypatch.setattr(site, "allowed", lambda url: not url.endswith("-1"))
    fetched = []

    class R:
        text = page("mcdonalds_ad.html")

    monkeypatch.setattr(site, "get", lambda url, **kw: fetched.append(url) or R())
    out = site.fetch(SearchQuery(), set())
    assert fetched == ["https://team.lidl.ch/de/jobs/b-2"] and [l.source_id for l in out] == ["2"]


def test_new_ads_flow_through_matching_and_storage(conn):
    from modules.jobs.models import init_db

    init_db(conn)
    url = "https://jobs.mcdonalds.ch/crew-member/job/P8-317976-1"
    lst = parse_job_page(page("mcdonalds_ad.html"), url, "P8-317976-1", cfg("mcdonalds"))
    assert store_listings(conn, [lst], set()) == 1
    row = conn.execute("SELECT source, bucket, canton FROM listings WHERE source_id='P8-317976-1'").fetchone()
    assert (row["source"], row["bucket"], row["canton"]) == ("mcdonalds", "good", "VD")


@pytest.mark.parametrize("location,region,code", [
    ("7302 Landquart", "Zizers", "GR"),        # Manpower: municipality in the region field
    ("9602 Bazenheid", "Lütisburg", "SG"),
    ("1260 Nyon", "", "VD"), ("1290 Versoix", "", None),  # shared postcode start: unknown, not a guess
    ("Netstal Wiggispark - Mollisers", "Glar", "GL"),      # Coop: cut-off canton name
    ("8001 Zürich", "Bern", "ZH"),             # the town wins over the region field
])
def test_place_canton(location, region, code):
    from modules.jobs.sources.sitemap_site import place_canton

    assert place_canton(location, region) == code


def test_checked_employer_sites_are_registered():
    auto = {s.id for s in all_sources() if s.mode == "auto"}
    assert {"hotelgastrojobs", "swisspost", "spar", "honegger", "bellfood", "zermatt", "davosklosters", "zfv"} <= auto
    assisted = {s.id for s in all_sources() if s.mode == "assisted"}
    assert not ({"swisspost", "spar", "honegger", "bellfood", "zfv", "denner"} & assisted)  # no duplicate manual rows


def test_skip_text_drops_foreign_ads(monkeypatch):
    import modules.jobs.sources.sitemap_site as ss
    site = SitemapSite(cfg("bellfood"))
    de = "Produktionshelfer\nBell Deutschland GmbH & Co. KG\nKönigstraße 3\n26676 Harkebrügge"
    ch = "Produktionshelfer\nBell Schweiz AG\nElsässerstrasse 174\n4056 Basel"
    pages = {"https://career.bellfoodgroup.com/de/stelle/a-1": de, "https://career.bellfoodgroup.com/de/stelle/b-2": ch}
    monkeypatch.setattr(site, "plan", lambda q, k: [(u, u[-1], "x") for u in pages])
    monkeypatch.setattr(site, "allowed", lambda u: True)
    monkeypatch.setattr(site, "get", lambda u: type("R", (), {"text": f"<html><body><main><h1>Produktionshelfer</h1>{pages[u].replace(chr(10), '<br>')}</main></body></html>"})())
    ads = site.fetch(SearchQuery(), set())
    assert [a.source_id for a in ads] == ["2"]
    assert "1" in ss._REJECTED["bellfood"]
