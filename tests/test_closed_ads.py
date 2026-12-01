"""Ads that went offline: sources say what is online, the scan closes what vanished."""
from modules.jobs.models import Listing, close_expired, init_db, list_listings, refresh_live, set_status
from modules.jobs.scan import run_scan
from modules.jobs.sources import SearchQuery, Source
from modules.jobs.sources.jobroom import parse_item


def ad(i, **kw):
    return Listing("sm", i, "Kitchen helper", "Hotel", "Zermatt", None, "English speaking team. No experience needed.",
                   f"http://x/{i}", **kw)


class Sitemapish(Source):
    id, name, mode, live_complete = "sm", "Sitemap site", "auto", True
    online: list[str] = []

    def fetch(self, query, known_ids):
        self.live_ids = set(self.online)
        return [ad(i) for i in self.online if i not in known_ids]


def scan(conn, src):
    return run_scan(conn, [src], set(), SearchQuery(keywords=["x"]))


def ids(conn, **kw):
    return {r["source_id"] for r in list_listings(conn, **kw)}


def test_ad_missing_twice_is_closed_and_comes_back(conn):
    init_db(conn)
    src = Sitemapish()
    src.online = ["a", "b", "c"]
    scan(conn, src)
    src.online = ["a", "b"]
    scan(conn, src)
    assert ids(conn) == {"a", "b", "c"}          # one miss is not enough
    rep = scan(conn, src)
    assert rep.per_source["sm"]["closed"] == 1
    assert ids(conn) == {"a", "b"}
    assert ids(conn, include_closed=True) == {"a", "b", "c"}
    src.online = ["a", "b", "c"]
    scan(conn, src)
    assert ids(conn) == {"a", "b", "c"}          # listed again: reopened


def test_short_list_is_not_trusted(conn):
    init_db(conn)
    src = Sitemapish()
    src.online = [str(i) for i in range(10)]
    scan(conn, src)
    src.online = ["0"]                            # site broke: one ad left of ten
    for _ in range(3):
        scan(conn, src)
    assert len(ids(conn)) == 10


def test_saved_ad_stays_visible_when_closed(conn):
    init_db(conn)
    src = Sitemapish()
    src.online = ["a", "b"]
    scan(conn, src)
    row = next(r for r in list_listings(conn) if r["source_id"] == "b")
    set_status(conn, row["id"], "saved")
    src.online = ["a"]
    scan(conn, src), scan(conn, src)
    rows = {r["source_id"]: r for r in list_listings(conn)}
    assert set(rows) == {"a", "b"} and rows["b"]["closed_at"]


def test_incomplete_source_never_closes_by_absence(conn):
    init_db(conn)
    src = Sitemapish()
    src.live_complete = False
    src.online = ["a", "b"]
    scan(conn, src)
    src.online = ["a"]
    for _ in range(3):
        scan(conn, src)
    assert ids(conn) == {"a", "b"}


def test_expired_by_its_own_end_date(conn):
    init_db(conn)
    refresh_live(conn, "sm", set(), False)
    class S(Source):
        id, name, mode = "sm", "S", "auto"
        def fetch(self, query, known_ids):
            return [ad("old", expires="2020-01-01"), ad("new", expires="2999-01-01")]
    scan(conn, S())
    assert ids(conn) == {"new"}
    assert close_expired(conn) == 0


def test_jobroom_keeps_end_date():
    item = {"jobAdvertisement": {"id": "x", "jobContent": {
        "jobDescriptions": [{"languageIsoCode": "en", "title": "Cleaner", "description": "Cleaning."}],
        "location": {"city": "Bern"}}, "publication": {"startDate": "2026-11-26", "endDate": "2026-12-26"}}}
    assert parse_item(item).expires == "2026-12-26"


def test_jobroom_tags_ads_with_the_group_they_were_found_under(monkeypatch):
    from modules.jobs.sources.jobroom import JobRoom

    def item(i):
        return {"jobAdvertisement": {"id": i, "jobContent": {
            "jobDescriptions": [{"languageIsoCode": "en", "title": "Helper", "description": "Help."}],
            "location": {"city": "Bern"}}, "publication": {"startDate": "2026-11-26"}}}

    class R:
        def __init__(self, data): self.data = data
        def json(self): return self.data

    src = JobRoom()
    monkeypatch.setattr(src, "post", lambda url, **kw: R([item("a"), item("b")]))
    monkeypatch.setattr(src, "get", lambda url, **kw: R(item(url.rsplit("/", 1)[1])))
    out = src.fetch(SearchQuery(occupations=["911"]), {"b"})
    assert [l.source_id for l in out] == ["a"] and out[0].extra["isco"] == "911"
    assert src.live_ids == {"a", "b"}          # the known ad counts as online too
