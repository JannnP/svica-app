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
