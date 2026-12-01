from core.registry import discover_modules
from core.settings import get_setting, set_setting


def test_home_lists_modules(client):
    r = client.get("/")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    for m in discover_modules():
        assert m.name in html
    assert 'href="/apartments"' in html  # Apartments is built: a link, not a greyed "soon" label


def test_settings_roundtrip(conn):
    set_setting("jobs", "x", [1, 2], conn=conn)
    assert get_setting("jobs", "x", conn=conn) == [1, 2]
    assert get_setting("jobs", "missing", "dflt", conn=conn) == "dflt"
    set_setting("jobs", "x", {"a": 1}, conn=conn)
    assert get_setting("jobs", "x", conn=conn) == {"a": 1}


def test_home_first_run_then_apply_next_and_follow_up(client, app):
    html = client.get("/").get_data(as_text=True)
    assert "Not scanned yet" in html and "Set places and job types" in html

    text = ("Hotel in Zermatt. English speaking team. No experience needed. "
            "We are a small family hotel looking for a kitchen helper for the winter season. "
            "You wash dishes, keep the kitchen clean and help the cooks prepare breakfast and dinner. "
            "Accommodation in the staff house is available. Start in December, until April.")
    client.post("/jobs/import", json={"items": [{"title": "Kitchen helper", "url": "https://www.jobs.ch/en/vacancies/detail/h1/",
                                                 "text": text}]})
    from datetime import date, timedelta
    from core.db import connect
    from modules.hidden_jobs import store
    conn = connect(app.config["DB_PATH"])
    emp = conn.execute("SELECT id, name FROM hj_employers LIMIT 1").fetchone()
    store.add_application(conn, emp["id"], "hr", date.today() - timedelta(days=12))
    conn.close()

    html = client.get("/").get_data(as_text=True)
    assert "Apply next" in html and "Kitchen helper" in html and "Mark applied" in html
    assert "Follow up" in html and "2 days late" in html
