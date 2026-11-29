from core.registry import discover_modules
from core.settings import get_setting, set_setting


def test_home_lists_modules(client):
    r = client.get("/")
    assert r.status_code == 200
    html = r.get_data(as_text=True)
    for m in discover_modules():
        assert m.name in html
    assert "soon" in html  # apartments placeholder


def test_settings_roundtrip(conn):
    set_setting("jobs", "x", [1, 2], conn=conn)
    assert get_setting("jobs", "x", conn=conn) == [1, 2]
    assert get_setting("jobs", "missing", "dflt", conn=conn) == "dflt"
    set_setting("jobs", "x", {"a": 1}, conn=conn)
    assert get_setting("jobs", "x", conn=conn) == {"a": 1}
