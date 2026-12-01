"""Job families (Filters > Job types), the Job-Room occupation filter and its experience field."""
from modules.jobs.matcher import job_families, score
from modules.jobs.models import Listing
from modules.jobs.scan import DEFAULT_KEYWORDS, families, jobroom_codes_for, keywords_for
from modules.jobs.sources import SearchQuery
from modules.jobs.sources.jobroom import JobRoom, parse_item


def ad(title, text="No experience needed. English speaking team."):
    return Listing("t", "1", title, "C", "Bern", "BE", text, "http://x")


def test_family_ids_match_title_rules():
    assert set(families()) == set(job_families())


def test_default_keywords_cover_all_families_and_stay_short():
    assert 35 <= len(DEFAULT_KEYWORDS) <= 45
    assert len(set(DEFAULT_KEYWORDS)) == len(DEFAULT_KEYWORDS)
    assert keywords_for({"cleaning"}) == families()["cleaning"]["keywords"]


def test_unticked_family_title_is_not_entry_evidence():
    title_only = ad("Lagermitarbeiter", "Sie arbeiten im Lager. English speaking team.")
    assert score(title_only, set()).bucket == "good"
    assert score(title_only, set(), {"hospitality"}).bucket == "possible"


def test_new_family_titles_are_entry_level():
    for title in ("Erntehelfer", "Liftmitarbeiter", "Bauhelfer", "Montagemitarbeiter", "Car wash helper", "Au pair",
                  "Opérateur en horlogerie", "Regalauffüller", "Event staff", "Hilfsgärtner"):
        assert score(ad(title), set()).bucket == "good", title


def test_skilled_versions_stay_out():
    for title in ("Polymechaniker EFZ", "Vorarbeiter Bau", "Gärtner EFZ", "Chef de partie", "Maçon CFC"):
        assert score(ad(title), set()).bucket == "hidden", title
    assert score(ad("Aide-maçon"), set()).bucket == "good"


def test_jobroom_codes():
    assert "911" in jobroom_codes_for({"cleaning"})
    assert jobroom_codes_for({"childcare"}) == []


class _Resp:
    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data


def test_jobroom_occupation_filter_is_sent(monkeypatch):
    src = JobRoom()
    bodies = []
    monkeypatch.setattr(src, "post", lambda url, **kw: bodies.append((kw["params"]["page"], kw["json"])) or _Resp([]))
    src.fetch(SearchQuery(keywords=["Küchenhilfe"], occupations=["911", "941"]), set())
    occ = [b for _, b in bodies if b["professionCodes"]]
    # one search per group: Job-Room serves only the first 100 results of each search
    assert [b["professionCodes"] for b in occ] == [[{"type": "CHISCO3", "value": "911"}], [{"type": "CHISCO3", "value": "941"}]]
    assert all(b["keywords"] == [] for b in occ) and all(p == 0 for p, _ in bodies)
    assert [b["keywords"] for _, b in bodies if not b["professionCodes"]] == [["Küchenhilfe"]]


def test_jobroom_one_failed_search_does_not_lose_the_others(monkeypatch):
    src = JobRoom()
    item = {"jobAdvertisement": {"id": "ok1", "jobContent": {
        "jobDescriptions": [{"languageIsoCode": "en", "title": "Cleaner", "description": "x"}], "location": {}, "company": {}}}}
    calls = []

    def post(url, **kw):
        calls.append(1)
        if len(calls) == 1:
            raise ConnectionError("blip")
        return _Resp([item])

    monkeypatch.setattr(src, "post", post)
    monkeypatch.setattr(src, "get", lambda url, **kw: _Resp(item))
    out = src.fetch(SearchQuery(keywords=["a", "b"]), set())
    assert [l.source_id for l in out] == ["ok1"]


def test_jobroom_experience_field_becomes_a_line():
    item = {"jobAdvertisement": {"id": "x1", "jobContent": {
        "jobDescriptions": [{"languageIsoCode": "en", "title": "Kitchen helper", "description": "Help in the kitchen."}],
        "location": {}, "company": {"name": "H"},
        "occupations": [{"workExperience": "MORE_THAN_1_YEAR"}]}}}
    lst = parse_item(item)
    assert "[Job-Room experience field] More than 1 year of experience." in lst.text
    # an entry-level title with only "more than 1 year": an unclear point (Long shot), not a wall
    r = score(lst, set())
    assert r.bucket == "possible" and any(x.group == "experience" and x.effect == "cap" for x in r.reasons)
    lst.text = lst.text.replace("More than 1 year", "More than 3 years")
    assert score(lst, set()).bucket == "hidden"


def test_filters_page_has_job_types(client):
    html = client.get("/jobs/filters").get_data(as_text=True)
    assert "What jobs" in html and 'name="families"' in html and "jobroom_occupations" in html
    client.post("/jobs/filters", data={"all_switzerland": "1", "families": ["cleaning"], "near_km": "0"})
    html = client.get("/jobs/filters").get_data(as_text=True)
    import re
    scan_words = re.search(r'name="keywords"[^>]*>([^<]*)</textarea>', html).group(1)
    assert "Reinigungsmitarbeiter" in scan_words and "Küchenhilfe" not in scan_words


def test_full_text_budget_is_shared_between_searches(monkeypatch):
    import modules.jobs.sources.jobroom as jr

    def items(prefix, n):
        return [{"jobAdvertisement": {"id": f"{prefix}{i}", "jobContent": {
            "jobDescriptions": [{"languageIsoCode": "en", "title": "x", "description": "x"}], "location": {}, "company": {}}}}
            for i in range(n)]

    answers = [items("a", 5), items("b", 5)]
    src = JobRoom()
    monkeypatch.setattr(jr, "MAX_DETAILS_PER_SCAN", 4)
    monkeypatch.setattr(src, "post", lambda url, **kw: _Resp(answers.pop(0)))
    monkeypatch.setattr(src, "get", lambda url, **kw: _Resp(None))
    out = src.fetch(SearchQuery(keywords=[], occupations=["911", "933"]), {"older"})
    assert [l.source_id for l in out] == ["a0", "b0", "a1", "b1"]


def test_new_assisted_links():
    from modules.jobs.sources.assisted import assisted_sources

    src = {s.id: s for s in assisted_sources()}
    q = SearchQuery(keywords=["kitchen", "chalet"], cantons=["VS"])
    assert src["coople"].search_urls(q) == [("Coople (hourly and temp work)", "https://www.coople.com/ch/en/workers/hospitality-jobs")]
    assert src["skijobs"].search_urls(q)[0] == ("kitchen", "https://www.skijobs.com/jobs/search?q=kitchen&l=Switzerland")
    assert len(src["bestskijobs"].search_urls(q)) == 1


def test_filters_save_goes_back_to_jobs_and_confirms(client):
    r = client.post("/jobs/filters", data={"all_switzerland": "1", "families": ["cleaning"], "near_km": "0"})
    assert r.status_code == 302 and r.headers["Location"].endswith("/jobs/")
    html = client.get("/jobs/").get_data(as_text=True)
    assert "Filters saved." in html and 'class="flash success"' in html
    html = client.get("/jobs/filters").get_data(as_text=True)
    assert "<details class=\"fsec advanced\"" in html and " open" not in html.split("<details class=\"fsec advanced\"")[1].split(">")[0]
