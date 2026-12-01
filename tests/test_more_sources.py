from modules.jobs.models import collapse_duplicates


def row(source, title="Reinigungskraft (m/w/d) 60%", company="Hotel Alpina AG", location="Zermatt", status=None):
    return {"source": source, "title": title, "company": company, "location": location, "status": status}


def test_same_vacancy_on_two_sites_shows_once():
    out = collapse_duplicates([row("jobroom"), row("coop")])
    assert [r["source"] for r in out] == ["jobroom"] and out[0]["also_on"] == ["coop"]


def test_saved_copy_is_never_hidden_and_vague_rows_stay():
    assert len(collapse_duplicates([row("jobroom"), row("coop", status="saved")])) == 2
    assert len(collapse_duplicates([row("a", location=""), row("b", location="")])) == 2
    assert len(collapse_duplicates([row("a", company="Randstad staffing"), row("b", company="Randstad staffing")])) == 2


def test_different_town_or_title_is_not_a_duplicate():
    assert len(collapse_duplicates([row("a"), row("b", location="Visp")])) == 2
    assert len(collapse_duplicates([row("a"), row("b", title="Koch")])) == 2


def test_sitemap_cap_reports_backlog(monkeypatch):
    from modules.jobs.sources import SearchQuery
    from modules.jobs.sources.sitemap_site import SitemapSite
    cfg = {"id": "x", "name": "X", "homepage": "https://x.ch/", "sitemaps": ["https://x.ch/s.xml"],
           "link_pattern": "/job/", "id_pattern": "/job/(\\d+)", "max_new_per_scan": 2}
    s = SitemapSite(cfg)
    plan = [(f"https://x.ch/job/{i}", str(i), "Crew") for i in range(5)]
    monkeypatch.setattr(s, "plan", lambda q, k: plan)
    monkeypatch.setattr(s, "allowed", lambda u: True)
    import modules.jobs.sources.sitemap_site as m
    monkeypatch.setattr(m, "parse_job_page", lambda html, url, sid, cfg: type("L", (), {"canton": None})())
    monkeypatch.setattr(s, "get", lambda url: type("R", (), {"text": ""})())
    assert len(s.fetch(SearchQuery(), set())) == 2 and s.backlog == 3
