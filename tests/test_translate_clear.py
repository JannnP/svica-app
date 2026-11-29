"""Offline translation (with a fake model, so the tests do not need the 340 MB download) and Clear results."""
import pytest

from modules.jobs import translate
from modules.jobs.models import Listing, clear_results, init_db, list_listings, set_status
from modules.jobs.scan import store_listings

GERMAN_AD = Listing("jobroom", "de1", "Küchenhilfe gesucht", "Hotel Alpenblick", "Zermatt", "VS",
                    "Wir suchen eine Küchenhilfe.\nGute Deutschkenntnisse sind Voraussetzung.", "http://x")


@pytest.fixture
def fake_model(monkeypatch):
    calls = []

    def fake_translate_many(texts, lang):
        calls.append(list(texts))
        return [f"EN[{t}]" for t in texts]

    monkeypatch.setattr(translate, "available", lambda lang: lang in translate.LANGS)
    monkeypatch.setattr(translate, "translate_many", fake_translate_many)
    return calls


def test_cache_translates_each_text_once(conn, fake_model):
    init_db(conn)
    assert translate.translate(conn, ["Hallo Welt", "Hallo Welt"], "de") == {"Hallo Welt": "EN[Hallo Welt]"}
    assert translate.translate(conn, ["Hallo Welt"], "de") == {"Hallo Welt": "EN[Hallo Welt]"}
    assert fake_model == [["Hallo Welt"]]
    assert translate.cached(conn, ["Hallo Welt", "unbekannt"], "de") == {"Hallo Welt": "EN[Hallo Welt]"}


def test_without_models_nothing_breaks(conn, monkeypatch):
    init_db(conn)
    monkeypatch.setattr(translate, "available", lambda lang: False)
    assert translate.translate(conn, ["Hallo"], "de") == {}
    assert store_listings(conn, [GERMAN_AD], set()) == 1


def test_scan_translates_title_and_quoted_chips_not_full_text(conn, fake_model):
    init_db(conn)
    store_listings(conn, [GERMAN_AD], set())
    done = {t for batch in fake_model for t in batch}
    assert "Küchenhilfe gesucht" in done
    assert any("Deutschkenntnisse" in t for t in done)          # the red chip quote
    assert not any(t.startswith("Entry-level job") for t in done)  # app-made chips are already English
    assert GERMAN_AD.text not in done                            # full text only on click


def test_quote_detection():
    assert translate.is_quote("Gute Deutschkenntnisse")
    assert not translate.is_quote("Ad is in German: level not stated")
    assert translate.is_quote("Skilled role: Koch")          # English label, German word inside: the word is translated
    assert not translate.is_quote("Not clearly an entry-level job")


def test_page_shows_english_title_and_original(client, app, fake_model):
    from core.db import connect

    with app.app_context():
        conn = connect(app.config["DB_PATH"])
        init_db(conn)
        store_listings(conn, [GERMAN_AD], set())
        conn.close()
    client.post("/jobs/filters", data={"all_switzerland": "1", "show_hidden": "1", "near_km": "0"})
    html = client.get("/jobs/?tab=hidden").get_data(as_text=True)
    assert "EN[Küchenhilfe gesucht]" in html
    assert ">Küchenhilfe gesucht<" not in html          # only English is shown; the original stays in the DB
    assert "Entry-level job: Kitchen helper" in html    # English label, quote translated (glossary word)
    assert "Show ad in English" in html and "View original ad" in html
    import re

    lid = int(re.search(r"/jobs/(\d+)/translate", html).group(1))
    r = client.post(f"/jobs/{lid}/translate")
    assert r.status_code == 200 and r.get_json()["text"].startswith("EN[")


def test_translate_endpoint_without_models(client, app, monkeypatch):
    monkeypatch.setattr(translate, "available", lambda lang: False)
    r = client.post("/jobs/999/translate")
    assert r.status_code == 404


def test_filters_page_has_translation_section(client):
    html = client.get("/jobs/filters").get_data(as_text=True)
    assert "English translation" in html
    assert client.get("/jobs/translation/status").get_json()["state"] in ("idle", "running", "done", "error")


def test_clear_results_keeps_saved_and_applied(conn):
    init_db(conn)
    ads = [Listing("t", str(i), f"Cleaner {i}", "C", "Bern", "BE", "English speaking team.", f"http://{i}") for i in range(4)]
    store_listings(conn, ads, set())
    ids = {r["source_id"]: r["id"] for r in list_listings(conn, include_not_for_me=True)}
    set_status(conn, ids["0"], "saved")
    set_status(conn, ids["1"], "applied")
    set_status(conn, ids["2"], "not_for_me")
    assert clear_results(conn) == 2
    assert sorted(r["source_id"] for r in list_listings(conn, include_not_for_me=True)) == ["0", "1"]


def test_clear_button(client):
    html = client.get("/jobs/").get_data(as_text=True)
    assert "Clear results" in html and "confirm(" in html
    r = client.post("/jobs/clear")
    assert r.status_code == 302


def test_chip_parts():
    assert translate.chip_parts("Entry-level job: Servicemitarbeiterin") == ("Entry-level job: ", "Servicemitarbeiterin", "")
    assert translate.chip_parts("Führerschein (asks for: Driving licence B (car))") == ("", "Führerschein", " (asks for: Driving licence B (car))")
    assert translate.chip_parts("ohne Erfahrung") == ("", "ohne Erfahrung", "")
    assert translate.chip_parts("Ad is in German: level not stated") is None
    assert translate.english_chip("Entry-level job: Servicemitarbeiterin", {"Servicemitarbeiterin": "Service employee"}) == \
        "Entry-level job: Service employee"


def test_title_clean_up_and_glossary(conn, monkeypatch):
    seen = []

    def fake(texts, lang):
        seen.append((lang, list(texts)))
        return list(texts) if lang == "de" else [t.replace("Verkaufsberater", "Sales adviser") for t in texts]

    monkeypatch.setattr(translate, "available", lambda lang: lang in ("de", "fr"))
    monkeypatch.setattr(translate, "translate_many", fake)
    init_db(conn)
    out = translate.translate(conn, ["Verkaufsberater:in (m/w/d)", "Schreiner/Zimmermann Verpacker", "Femme de chambre"], "de")
    assert seen[0] == ("de", ["Verkaufsberater", "Schreiner / Zimmermann Verpacker", "Femme de chambre"])
    assert out["Verkaufsberater:in (m/w/d)"] == "Sales adviser"          # second model tried when the first changed nothing
    assert out["Schreiner/Zimmermann Verpacker"] == "Joiner / Carpenter Packer"  # glossary for words left as they were
    assert out["Femme de chambre"] == "Room attendant"


def test_german_level_chip_not_added_to_hidden_ads():
    from modules.jobs.matcher import score

    r = score(Listing("t", "1", "Küchenhilfe", "C", "Bern", "BE", "Wir suchen dich. Deutsch B1 erforderlich.", "u"), set())
    assert r.bucket == "hidden"
    assert not any(x.phrase.startswith("Ad is in German") for x in r.reasons)
