import json


def test_jobs_page_renders(client):
    r = client.get("/jobs/")
    assert r.status_code == 200
    assert "Scan" in r.get_data(as_text=True)


def test_import_json_then_listed_with_phrases(client):
    payload = {"items": [{"title": "Kitchen helper\nHotel X", "url": "https://www.jobs.ch/en/vacancies/detail/abc/?source=x",
                          "text": ("Hotel in Zermatt. English speaking team. No experience needed. "
                                  "We are a small family hotel looking for a kitchen helper for the winter season. "
                                  "You wash dishes, keep the kitchen clean and help the cooks prepare breakfast and dinner. "
                                  "Accommodation in the staff house is available. Start in December, until April.")}]}
    r = client.post("/jobs/import", json=payload)
    assert r.status_code == 201
    assert r.get_json() == {"imported": 1, "new": 1}
    html = client.get("/jobs/?tab=good").get_data(as_text=True)
    assert "Kitchen helper" in html and "No experience needed" in html and "(VS)" in html
    # same ad again (different tracking query) -> not new
    r = client.post("/jobs/import", json=payload)
    assert r.get_json()["new"] == 0


def test_import_form_from_bookmark(client):
    payload = {"items": [{"title": "Aide de cuisine", "url": "https://www.jobup.ch/en/jobs/detail/xyz/",
                          "text": "Nous recherchons. Débutant accepté."}]}
    r = client.post("/jobs/import", data={"payload": json.dumps(payload)})
    assert r.status_code == 201
    assert "Aide de cuisine" in r.get_data(as_text=True)


def test_import_rejects_junk(client):
    assert client.post("/jobs/import", json={}).status_code == 400
    assert client.post("/jobs/import", json={"items": []}).status_code == 400
    assert client.post("/jobs/import", json={"items": [{"title": "x", "url": "javascript:alert(1)"}]}).status_code == 400
    assert client.post("/jobs/import", data={"payload": "not json"}).status_code == 400
    assert client.get("/jobs/?tab=possible").status_code == 200


def test_filters_save_and_status(client):
    client.post("/jobs/import", json={"items": [{"title": "Driver", "url": "https://ch.indeed.com/viewjob?jk=123&from=x",
                                                "text": ("Driving licence B required. No experience needed. English speaking. Bern. "
                                                         "You deliver parcels to shops and homes in the city, load and unload the van "
                                                         "and help in the warehouse in quiet hours. Full-time, start as soon as possible. "
                                                         "We pay by the hour, overtime is paid extra, and you get a staff "
                                                         "discount. Send your CV by e-mail.")}]})
    html = client.get("/jobs/?tab=possible").get_data(as_text=True)
    assert "Driver" in html
    r = client.post("/jobs/filters", data={"all_switzerland": "1", "skills": ["driving_b"], "near_km": "0"})
    assert r.status_code == 302
    assert "Driver" in client.get("/jobs/?tab=good").get_data(as_text=True)
    # filter to Geneva only: Bern ad disappears
    client.post("/jobs/filters", data={"cantons": ["GE"], "skills": ["driving_b"], "near_km": "0"})
    assert "Driver" not in client.get("/jobs/?tab=good").get_data(as_text=True)


def test_assisted_page_has_bookmarklet(client):
    html = client.get("/jobs/assisted").get_data(as_text=True)
    assert "javascript:" in html and "jobs.ch" in html and "/jobs/import" in html


def test_list_page_import_is_marked_as_preview(client):
    from modules.jobs.matcher import PREVIEW_MARK
    from modules.jobs.routes import parse_import

    items = [{"title": "Kitchen helper", "url": "https://www.jobs.ch/en/vacancies/detail/a/", "text": "Kitchen helper Zermatt"},
             {"title": "Waiter", "url": "https://www.jobs.ch/en/vacancies/detail/b/", "text": "Waiter Bern"}]
    out = parse_import({"items": items})
    assert all(PREVIEW_MARK in l.text for l in out)
    single = parse_import({"items": items[:1]})
    assert PREVIEW_MARK not in single[0].text


# --- background scan -------------------------------------------------------------------------------------------

def _fake_sources(boom=False):
    import threading
    from modules.jobs.models import Listing
    from modules.jobs.sources import Source

    gate = threading.Event()

    class Fake(Source):
        id, name, mode = "fake", "Fake site", "auto"

        def fetch(self, query, known):
            gate.wait(5)
            return [Listing("fake", "1", "Housekeeping", "Hotel", "Zermatt", "VS", "Housekeeping, English ok", "https://x/1", None, None, None, None)]

    class Broken(Source):
        id, name, mode = "broken", "Broken site", "auto"

        def fetch(self, query, known):
            raise RuntimeError("blocked")

    return gate, [Fake(), Broken()]


def test_scan_runs_in_background_and_reports_progress(client, monkeypatch):
    from modules.jobs import bg_scan, routes

    bg_scan.reset()
    gate, sources = _fake_sources()
    monkeypatch.setattr(routes, "all_sources", lambda: sources)

    r = client.post("/jobs/scan", headers={"X-Requested-With": "fetch"})
    assert r.status_code == 202 and r.json["started"] is True          # returns at once, scan still running

    st = client.get("/jobs/scan/status").json
    assert st["state"] == "running" and st["total"] == 2 and st["done"] == 0
    assert st["current"] == "Fake site"

    # one scan at a time: a second press just shows the running one
    again = client.post("/jobs/scan", headers={"X-Requested-With": "fetch"})
    assert again.status_code == 200 and again.json["started"] is False
    assert b'data-state' in client.get("/").data and b'"running"' in client.get("/").data  # island on every page

    gate.set()
    bg_scan.wait()
    st = client.get("/jobs/scan/status").json
    assert st["state"] == "finished" and st["done"] == 2 and st["new"] == 1
    assert st["broken"] == ["Broken site"]
    assert [s["status"] for s in st["sources"]] == ["done", "error"]
    assert st["sources"][0]["new"] == 1 and st["sources"][1]["reason"]   # per-site detail for the island list

    # the result stays until dismissed, then the island is gone
    assert client.get("/jobs/scan/status").json["state"] == "finished"
    assert client.post("/jobs/scan/dismiss").json["state"] == "idle"
    bg_scan.reset()


def test_scan_without_js_redirects_back(client, monkeypatch):
    from modules.jobs import bg_scan, routes

    bg_scan.reset()
    gate, sources = _fake_sources()
    gate.set()
    monkeypatch.setattr(routes, "all_sources", lambda: sources)
    r = client.post("/jobs/scan", headers={"Referer": "http://localhost/"})
    assert r.status_code == 302
    bg_scan.wait()
    bg_scan.reset()


def test_scan_history_records_each_run_and_site(client, monkeypatch):
    from modules.jobs import bg_scan, history, routes

    bg_scan.reset()
    gate, sources = _fake_sources()
    gate.set()
    monkeypatch.setattr(routes, "all_sources", lambda: sources)
    for _ in range(2):                       # two scans: the broken site fails twice in a row
        client.post("/jobs/scan", headers={"X-Requested-With": "fetch"})
        bg_scan.wait()
        client.post("/jobs/scan/dismiss")

    html = client.get("/jobs/scans").data.decode()
    assert "1 failed" in html and "Broken site (2 scans in a row)" in html

    run_id = bg_scan.snapshot().get("run_id") or 2
    page = client.get(f"/jobs/scans/{run_id}").data.decode()
    assert "Broken site" in page and "The reader" not in page      # failed site listed with a readable reason
    assert "Technical detail" in page and "RuntimeError: blocked" in page
    assert page.index("Broken site") < page.index("Fake site")      # failures first
    assert "1 new" in page or "Nothing new" in page                 # second run finds nothing new
    assert client.get("/jobs/scans/999").status_code == 404
    bg_scan.reset()


def test_friendly_error_and_interrupted_run(conn):
    from modules.jobs import history
    from modules.jobs.models import init_db

    assert "bot protection" in history.friendly_error("HTTPError: 403 Forbidden")
    assert "did not answer" in history.friendly_error("ReadTimeout: timed out")
    assert history.friendly_error("weird") == "Something went wrong while reading this site."

    init_db(conn)
    rid = history.start_run(conn)
    init_db(conn)                            # app restarted while the scan was running
    assert conn.execute("SELECT status FROM scan_runs WHERE id=?", (rid,)).fetchone()[0] == "interrupted"


def _ad(i, title, company, place):
    return {"items": [{"title": title, "company": company, "location": place,
                       "url": f"https://jobs.mcdonalds.ch/job/{i}",
                       "text": ("No prior experience required. English speaking. We train you. " * 2 +
                                "Crew members work in a team in our restaurant, serve guests and keep things clean. " * 4)}]}


def test_same_job_in_several_places_is_one_card(client):
    for i, place in enumerate(["6010 Kriens", "8810 Horgen", "4051 Basel"]):
        client.post("/jobs/import", json=_ad(i, "Crew Member (m/f/d)" if i else "Crew Member", "McDonald's", place))
    client.post("/jobs/import", json=_ad(9, "Shift manager", "McDonald's", "6010 Kriens"))
    html = client.get("/jobs/?tab=good").get_data(as_text=True)
    assert html.count('class="card job') == 1  # three Crew Member ads = one job (the manager ad is another job)
    assert "3 places" in html and "Basel, Horgen, Kriens" in html
    assert "Not for me (all 3)" in html


def test_not_for_me_on_group_hides_all_places(client):
    import re

    for i, place in enumerate(["Kriens", "Horgen"]):
        client.post("/jobs/import", json=_ad(i, "Crew Member", "McDonald's", place))
    html = client.get("/jobs/?tab=good").get_data(as_text=True)
    ids = re.findall(r'name="ids" value="(\d+)"', html)
    assert len(ids) == 2
    client.post("/jobs/status", data={"ids": ids, "status": "not_for_me"})
    assert "Crew Member" not in client.get("/jobs/?tab=good").get_data(as_text=True)


def test_ads_without_company_are_not_merged(client):
    for i, place in enumerate(["Kriens", "Horgen"]):
        client.post("/jobs/import", json=_ad(i, "Crew Member", "", place))
    html = client.get("/jobs/?tab=good").get_data(as_text=True)
    assert html.count('class="card job') == 2


def test_view_and_housing_filters_keep_ads_that_do_not_say(client, app):
    from core.db import connect
    from modules.jobs.models import Listing, init_db
    from modules.jobs.scan import store_listings

    with app.app_context():
        conn = connect(app.config["DB_PATH"])
        init_db(conn)
        base = "English speaking team. No experience needed. "
        store_listings(conn, [
            Listing("t", "s", "Kitchen helper", "H", "Zermatt", "VS", base + "Seasonal job. Staff accommodation provided.", "http://s"),
            Listing("t", "p", "Kitchen helper", "H", "Bern", "BE", base + "Permanent position, 100%.", "http://p"),
            Listing("t", "u", "Kitchen helper", "H", "Basel", "BS", base + "Join our team.", "http://u"),
        ], set())
        conn.close()
    client.post("/jobs/filters", data={"all_switzerland": "1", "near_km": "0"})
    seasonal = client.get("/jobs/?tab=good&view=seasonal").get_data(as_text=True)
    assert "http://s" in seasonal and "http://u" in seasonal and "http://p" not in seasonal
    longterm = client.get("/jobs/?tab=good&view=longterm").get_data(as_text=True)
    assert "http://p" in longterm and "http://u" in longterm and "http://s" not in longterm
    housing = client.get("/jobs/?tab=good&housing=1").get_data(as_text=True)
    assert "http://s" in housing and "http://u" not in housing
    assert "Housing offered" in housing


def test_scan_menu_groups_and_remembers_selection(client, monkeypatch):
    from modules.jobs import bg_scan, routes

    bg_scan.reset()
    gate, sources = _fake_sources()
    gate.set()
    monkeypatch.setattr(routes, "all_sources", lambda: sources)
    page = client.get("/jobs/").data.decode()
    assert 'class="scan-menu"' in page and 'name="sources" value="fake"' in page and 'name="sources" value="broken"' in page
    assert "Specific companies" in page                     # sources without a group land in the default group

    # untick Broken site: only Fake runs, and the choice is remembered for the plain Scan button
    client.post("/jobs/scan", data={"sel": "1", "sources": ["fake"]}, headers={"X-Requested-With": "fetch"})
    bg_scan.wait()
    assert [s["id"] for s in bg_scan.snapshot()["sources"]] == ["fake"]
    client.post("/jobs/scan/dismiss")
    assert 'value="broken" checked' not in client.get("/jobs/").data.decode()
    client.post("/jobs/scan", headers={"X-Requested-With": "fetch"})
    bg_scan.wait()
    assert [s["id"] for s in bg_scan.snapshot()["sources"]] == ["fake"]
    client.post("/jobs/scan/dismiss")

    # nothing ticked is refused
    r = client.post("/jobs/scan", data={"sel": "1"}, headers={"X-Requested-With": "fetch"})
    assert r.status_code == 400 and "at least one" in r.json["error"]
    bg_scan.reset()
