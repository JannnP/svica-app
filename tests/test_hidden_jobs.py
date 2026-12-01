from datetime import date

from modules.hidden_jobs import store
from modules.hidden_jobs.checker import check_careers


class FakeResp:
    def __init__(self, text, status=200):
        self.text, self.status_code, self.ok = text, status, status < 400


class FakeSession:
    def __init__(self, pages):
        self.pages, self.headers, self.calls = pages, {}, []

    def get(self, url, timeout=0):
        self.calls.append(url)
        return self.pages[url]


def test_french_region_hidden_unless_included(conn):
    store.init_db(conn)
    de_only = store.list_employers(conn, "watch", include_other_regions=False)
    everything = store.list_employers(conn, "watch", include_other_regions=True)
    assert all(e["lang_region"] not in ("fr", "it") for e in de_only)
    assert any(e["lang_region"] == "fr" for e in everything)
    assert len(everything) > len(de_only)


def test_follow_up_after_10_days(conn):
    store.init_db(conn)
    store.add_application(conn, "breitling", "jobs@example.com", date(2026, 12, 1))
    apps = store.list_applications(conn, today=date(2026, 12, 10))
    assert apps[0]["follow_up_on"] == "2026-12-11"
    assert not apps[0]["follow_up_due"]
    assert store.list_applications(conn, today=date(2026, 12, 11))[0]["follow_up_due"]


def test_changed_page_is_flagged_and_shared_portal_fetched_once(conn):
    store.init_db(conn)
    emps = [e for e in store.list_employers(conn, "watch", True) if "swatchgroup" in (e["careers_url"] or "")]
    url = emps[0]["careers_url"]
    s1 = FakeSession({url: FakeResp("<main>Jobs: Operator</main>")})
    r1 = check_careers(conn, emps, session=s1, pause=0)
    assert s1.calls == [url] and r1["changed"] == []
    s2 = FakeSession({url: FakeResp("<main>Jobs: Operator, Polisher</main>")})
    r2 = check_careers(conn, emps, session=s2, pause=0)
    assert len(r2["changed"]) == len(emps)
    s3 = FakeSession({url: FakeResp("gone", 404)})
    r3 = check_careers(conn, emps, session=s3, pause=0)
    assert len(r3["broken"]) == len(emps)


def test_suggested_from_good_listings(conn):
    from modules.jobs.matcher import score
    from modules.jobs.models import Listing, init_db, upsert_listing

    init_db(conn)
    store.init_db(conn)
    lst = Listing("x", "1", "Helper", "Hotel Alpenblick", "Zermatt", "VS", "English speaking. No experience needed.", "u")
    upsert_listing(conn, lst, score(lst, set()))
    assert [s["company"] for s in store.suggested_employers(conn)] == ["Hotel Alpenblick"]
    store.add_employer(conn, "Hotel Alpenblick", "hotel", origin="learned")
    assert store.suggested_employers(conn) == []


def test_pages_render(client):
    for tab in ("watch", "hotel", "agency", "applications", "season"):
        r = client.get(f"/hidden-jobs/?tab={tab}")
        assert r.status_code == 200, tab
    assert "French likely needed" not in client.get("/hidden-jobs/?tab=watch").get_data(as_text=True)
    client.post("/hidden-jobs/settings", data={"include_french": "1"})
    assert "French likely needed" in client.get("/hidden-jobs/?tab=watch").get_data(as_text=True)


def test_valjob_is_never_fetched_automatically(conn):
    store.init_db(conn)
    emps = [e for e in store.list_employers(conn, None, True) if e["id"] == "valjob-biel"]
    assert emps and "valjob.ch" in emps[0]["careers_url"]
    s = FakeSession({})
    check_careers(conn, emps, session=s, pause=0)
    assert s.calls == []


def test_default_session_sends_the_app_user_agent(conn, monkeypatch):
    import modules.hidden_jobs.checker as checker
    from modules.jobs.sources import USER_AGENT

    made = []

    class Sess(FakeSession):
        def __init__(self):
            super().__init__({emps[0]["careers_url"]: FakeResp("<main>x</main>")})
            self.headers = {"User-Agent": "python-requests/2"}
            made.append(self)

    store.init_db(conn)
    emps = [e for e in store.list_employers(conn, None, True) if e["id"] == "fortis"]
    monkeypatch.setattr(checker.requests, "Session", Sess)
    check_careers(conn, emps, pause=0)
    assert made[0].headers["User-Agent"] == USER_AGENT


def test_employer_urls_are_set():
    import json

    emps = json.loads(store.DATA.read_text(encoding="utf-8"))["employers"]
    assert len(emps) == 50
    assert all(e["careers_url"].startswith("https://") for e in emps if e["id"] != "rolex-biel")
    from modules.hidden_jobs.routes import INDUSTRY_IDS

    assert {e["industry"] for e in emps} == set(INDUSTRY_IDS)


def test_new_industry_tabs_render(client):
    for tab in ("resort", "logistics", "farm", "cleaning"):
        html = client.get(f"/hidden-jobs/?tab={tab}").get_data(as_text=True)
        assert "Resorts &amp; lifts" in html


# ---- career check in the island ----

class _Sess:
    def __init__(self, pages):
        self.pages, self.headers, self.calls = pages, {}, []

    def get(self, url, timeout=0):
        self.calls.append(url)
        return self.pages.get(url) or FakeResp("<main>default</main>")


def test_first_check_is_baseline_then_no_change_then_changed_sticky(conn):
    store.init_db(conn)
    emps = [e for e in store.list_employers(conn, "watch", True) if e["careers_url"]][:1]
    url = emps[0]["careers_url"]
    r1 = check_careers(conn, emps, session=_Sess({url: FakeResp("<main>A</main>")}), pause=0)
    assert r1["baseline"] == [emps[0]["name"]] and r1["changed"] == []
    assert store.list_employers(conn, "watch", True)[0]["check"]["kind"] in ("baseline", "changed", "same")
    st = {e["id"]: e["check"] for e in store.list_employers(conn, None, True)}[emps[0]["id"]]
    assert st["kind"] == "baseline" and "tarting point" in st["text"]
    r2 = check_careers(conn, emps, session=_Sess({url: FakeResp("<main>A</main>")}), pause=0)
    assert r2["unchanged"] == [emps[0]["name"]]
    st = {e["id"]: e["check"] for e in store.list_employers(conn, None, True)}[emps[0]["id"]]
    assert st["kind"] == "same" and st["text"].startswith("No change since")
    check_careers(conn, emps, session=_Sess({url: FakeResp("<main>B</main>")}), pause=0)
    check_careers(conn, emps, session=_Sess({url: FakeResp("<main>B</main>")}), pause=0)   # still flagged until "Seen it"
    e = {x["id"]: x for x in store.list_employers(conn, None, True)}[emps[0]["id"]]
    assert e["check"]["kind"] == "changed" and e["changes"] == 1
    check_careers(conn, emps, session=_Sess({url: FakeResp("<main>C</main>")}), pause=0)
    assert {x["id"]: x for x in store.list_employers(conn, None, True)}[emps[0]["id"]]["changes"] == 2
    store.clear_changed(conn, emps[0]["id"])
    assert {x["id"]: x for x in store.list_employers(conn, None, True)}[emps[0]["id"]]["changes"] == 0


def test_manual_only_sites_are_never_fetched(conn):
    store.init_db(conn)
    emps = [{"id": "x", "name": "X", "careers_url": "https://www.valjob.ch/jobs"}]
    s = _Sess({})
    assert check_careers(conn, emps, session=s, pause=0)["checked"] == 0 and s.calls == []


def test_pause_between_real_requests_only(conn, monkeypatch):
    import modules.hidden_jobs.checker as checker
    store.init_db(conn)
    emps = [{"id": f"e{i}", "name": f"E{i}", "careers_url": f"https://a{i}.example/jobs"} for i in range(3)]
    for e in emps:
        conn.execute("INSERT INTO hj_employers (id,name,industry,careers_url,added_on) VALUES (?,?,?,?,?)", (e["id"], e["name"], "watch", e["careers_url"], "2026-12-01"))
    sleeps = []
    monkeypatch.setattr(checker.time, "sleep", lambda s: sleeps.append(s))
    check_careers(conn, emps, session=_Sess({}), pause=2.5)
    assert sleeps == [2.5, 2.5]   # between 3 requests, not after the last


def test_background_check_and_island_state(app, monkeypatch):
    import modules.hidden_jobs.checker as checker
    from modules.hidden_jobs import bg_check

    class Sess(_Sess):
        def __init__(self):
            super().__init__({})
            self.headers = {}
    monkeypatch.setattr(checker.requests, "Session", Sess)
    monkeypatch.setattr(checker.time, "sleep", lambda s: None)
    bg_check.reset()
    c = app.test_client()
    r = c.post("/hidden-jobs/check", headers={"X-Requested-With": "fetch"}, data={"tab": "hotel"})
    assert r.status_code == 202 and r.get_json()["kind"] == "careers"
    bg_check.wait()
    st = c.get("/island/status").get_json()
    assert st["kind"] == "careers" and st["state"] == "finished"
    assert st["checked"] > 5 and len(st["baseline"]) == st["checked"]      # all groups, first run = baseline
    assert st["page_url"].endswith("tab=hotel") and all(s["note"] for s in st["sources"])
    page = c.get("/jobs/").get_data(as_text=True)                          # the island is on every page
    assert 'id="scan-island"' in page and "careers" in page
    # while a task is unfinished/finished a scan can still start; a second check while running is refused
    c.post("/island/dismiss")
    assert c.get("/island/status").get_json()["state"] == "idle"
    bg_check.reset()
