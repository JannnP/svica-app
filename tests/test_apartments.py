import json
from datetime import date

from modules.apartments import models, targets
from modules.apartments.facts import extract
from modules.apartments.scoring import Settings, assess

AD = ("Möblierte 2.5-Zimmer-Wohnung in Zermatt. Miete: CHF 1'850.- pro Monat inkl. Nebenkosten. Kaution 3 Monatsmieten. "
      "Bezug ab 01.12.2026, befristet bis April. 52 m². Betreibungsauszug erforderlich. English spoken. "
      "Schöne Wohnung nahe Bahnhof, mit Balkon und Blick auf das Matterhorn, ideal für Saisonarbeiter in Hotels und Restaurants "
      "von Zermatt, Zimmer hell und ruhig gelegen, Waschmaschine im Haus, Bushaltestelle vor der Tür.")


def test_facts_from_german_ad():
    f = extract("Möblierte 2.5-Zimmer-Wohnung", AD)
    assert (f.rent, f.rent_kind, f.rooms, f.size) == (1850, "gross", 2.5, 52)
    assert f.furnished is True and f.utilities_incl is True and f.lease == "short"
    assert f.available == "2026-12-01" and f.deposit_months == 3
    assert "debt_extract" in f.flags and "english" in f.flags and f.scam == []


def test_rent_ignores_deposit_and_utilities():
    f = extract("Wohnung", "Kaution CHF 4500. Nebenkosten CHF 200. Mietzins CHF 1500 pro Monat.")
    assert f.rent == 1500


def test_unfurnished_and_not_a_home():
    assert extract("Wohnung", "Unmöblierte Wohnung, unbefristet, CHF 1400.").furnished is False
    assert extract("Parkplatz Zürich", "Einstellhalle CHF 180").kind == "other"
    assert extract("Wohnung", "Eigentumswohnung zu verkaufen, Kaufpreis CHF 900000").kind == "other"


def test_scam_signs():
    f = extract("WG-Zimmer", "Zimmer 400 CHF. Please pay deposit first by Western Union. Keys sent by post, I am abroad.")
    assert len(f.scam) >= 3 and f.kind == "shared"


def apt(**kw):
    base = dict(kind="flat", rent=1500, rooms=2.5, furnished=None, utilities_incl=None, lease="", min_months=None,
                available=None, deposit_months=None, deposit_chf=None, flags=[], scam=[], lat=46.02, lon=7.75, text_len=900)
    base.update(kw)
    return base


ZERMATT = [{"label": "Luka", "lat": 46.02, "lon": 7.75}]


def test_season_prefers_furnished_short_and_near():
    r = assess(apt(furnished=True, lease="short", utilities_incl=True), Settings("season"), ZERMATT)
    assert r.bucket == "good" and r.score >= 80
    plain = assess(apt(), Settings("season"), ZERMATT)
    assert plain.score < r.score


def test_long_profile_flips_furnished():
    r = assess(apt(furnished=True, lease="short"), Settings("long"), ZERMATT)
    assert r.score < assess(apt(lease="long"), Settings("long"), ZERMATT).score


def test_hide_rules():
    s = Settings("season", max_rent=800)
    assert assess(apt(), s, ZERMATT).bucket == "hidden"
    assert assess(apt(flags=["swiss_only"]), Settings(), ZERMATT).bucket == "hidden"
    assert assess(apt(flags=["needs_c"]), Settings(), ZERMATT).bucket == "hidden"
    assert assess(apt(kind="other"), Settings(), ZERMATT).bucket == "hidden"
    assert assess(apt(min_months=24), Settings(), ZERMATT).bucket == "hidden"
    far = assess(apt(lat=47.37, lon=8.54), Settings(), ZERMATT)
    assert far.bucket == "hidden" and "km from Luka" in far.reasons[0].text


def test_betreibungsauszug_lowers_but_never_hides():
    r = assess(apt(flags=["debt_extract"], furnished=True, lease="short"), Settings(), ZERMATT)
    assert r.bucket != "hidden"
    assert any("Betreibungsauszug" in x.text and x.points == -10 for x in r.reasons)


def test_scam_caps_score_and_deposit_over_three_months():
    r = assess(apt(deposit_months=5, furnished=True, lease="short"), Settings(), ZERMATT)
    assert r.scam and "maximum is 3" in r.scam[0]
    assert r.score < 70


def test_unknowns_block_good():
    r = assess(apt(rent=None, furnished=True, lease="short"), Settings(), ZERMATT)
    assert "rent" in r.unknown and r.bucket == "possible"


def test_income_and_start_date():
    s = Settings("season", income=4500, people=1, start="2026-12-01")
    r = assess(apt(rent=1200, available="2026-12-05"), s, ZERMATT, date(2026, 11, 1))
    texts = [x.text for x in r.reasons]
    assert any("% of your income" in t for t in texts) and "Free when the job starts" in texts


def test_people_split_whole_flat():
    s = Settings("season", max_rent=1000, people=2)
    assert assess(apt(rent=1800), s, ZERMATT).bucket != "hidden"      # 900 each
    assert assess(apt(rent=1800, kind="room"), s, ZERMATT).bucket == "hidden"


def test_store_keeps_status_when_resent(conn):
    models.init_db(conn)
    i, new = models.save_apartment(conn, title="Studio Zermatt", text=AD, url="https://flatfox.ch/en/flat/x/1/?utm=a")
    assert new
    models.set_status(conn, i, "saved")
    j, new2 = models.save_apartment(conn, title="Studio Zermatt", text=AD, url="https://flatfox.ch/en/flat/x/1/")
    assert j == i and not new2
    row = models.list_apartments(conn)[0]
    assert row["status"] == "saved" and row["source"] == "flatfox" and row["canton"] == "VS" and row["rent"] == 1850


def test_typed_facts_win_over_text(conn):
    models.init_db(conn)
    i, _ = models.save_apartment(conn, title="x", text="CHF 2000 pro Monat", overrides={"rent": 1700, "furnished": True})
    row = models.list_apartments(conn)[0]
    assert row["rent"] == 1700 and row["furnished"] is True


def test_pages_render_and_menu_is_live(client):
    for url in ("/apartments/", "/apartments/add", "/apartments/find", "/apartments/filters", "/apartments/with-job"):
        assert client.get(url).status_code == 200
    home = client.get("/").get_data(as_text=True)
    assert 'href="/apartments"' in home and "soon" not in home.split("Apartments")[1][:40]


def test_add_form_then_listed_with_score(client):
    client.post("/apartments/filters", data={"profile": "season", "targets_raw": "Luka, Zermatt", "people": "1"})
    r = client.post("/apartments/add", data={"title": "Zermatt flat", "text": AD, "location": "Zermatt"}, follow_redirects=True)
    html = r.get_data(as_text=True)
    assert "Zermatt flat" in html and "CHF 1’850" in html and "under 1 km to Luka" in html and "Furnished" in html


def test_add_needs_title_or_text(client):
    assert "Add a title" in client.post("/apartments/add", data={}).get_data(as_text=True)


def test_import_json_and_form(client):
    payload = {"items": [{"title": "2.5 Zimmer Zermatt", "url": "https://www.homegate.ch/rent/123", "text": AD}]}
    r = client.post("/apartments/import", json=payload)
    assert r.status_code == 201 and r.get_json() == {"imported": 1, "new": 1}
    assert client.post("/apartments/import", json=payload).get_json()["new"] == 0
    r = client.post("/apartments/import", data={"payload": json.dumps(payload)})
    assert r.status_code == 201 and "2.5 Zimmer Zermatt" in r.get_data(as_text=True)


def test_import_rejects_junk(client):
    assert client.post("/apartments/import", json={}).status_code == 400
    assert client.post("/apartments/import", json={"items": [{"title": "x", "url": "javascript:alert(1)"}]}).status_code == 400
    assert client.post("/apartments/import", data={"payload": "nope"}).status_code == 400


def test_status_and_tabs(client):
    client.post("/apartments/import", json={"items": [{"title": "Matterhorn view", "url": "https://flatfox.ch/en/flat/a/1/", "text": AD}]})
    client.post("/apartments/1/status", data={"status": "contacted"})
    assert "Matterhorn view" in client.get("/apartments/?tab=progress").get_data(as_text=True)
    client.post("/apartments/1/status", data={"status": "not_for_me"})
    assert "Matterhorn view" not in client.get("/apartments/?tab=good").get_data(as_text=True)


def test_targets_parse_and_unknown_town():
    ok, bad = targets.parse_lines("Luka, Zermatt\nDavos\nAna, Atlantis")
    assert [t["town"] for t in ok] == ["Zermatt", "Davos"] and bad == ["Ana, Atlantis"]


def test_jobs_with_housing(client, app):
    payload = {"items": [{"title": "Kitchen helper Hotel X", "url": "https://www.jobs.ch/en/vacancies/detail/abc/",
                          "text": ("Hotel in Zermatt. English speaking team. No experience needed. We are a small family hotel looking for "
                                   "a kitchen helper for the winter season. You wash dishes and help the cooks. Staff accommodation is "
                                   "available in the house. Start in December, until April, a friendly small team.")}]}
    assert client.post("/jobs/import", json=payload).status_code == 201
    html = client.get("/apartments/with-job").get_data(as_text=True)
    assert "Kitchen helper" in html and "accommodation" in html
    assert "a room or staff housing" in client.get("/apartments/").get_data(as_text=True)


# ---------- saved searches, filters, runs ----------
from modules.apartments import filters as flt, runner, sites


def test_facts_beds_pets_kinds():
    f = extract("Ferienwohnung Zermatt", "Serviced apartment, 3 bedrooms, 6 beds, pets allowed, parking, balcony, lift, CHF 2400.")
    assert f.kind == "serviced" and f.beds == 6 and f.pets is True and f.parking and f.balcony and f.lift
    assert extract("Personalzimmer", "Personalzimmer für Mitarbeiter im Hotel, CHF 400").kind == "staff"
    assert extract("Chalet", "Einfamilienhaus mit Garten, CHF 3200").kind == "house"


def test_filters_summary_and_matches():
    f = flt.from_dict({"kinds": ["flat"], "town": "Zermatt", "radius_km": 20, "people": 2, "rent_max_pp": 900})
    assert "Flat" in flt.summary(f) and "Zermatt" in flt.summary(f)
    ok = dict(kind="flat", rent=1600, rooms=2.5, beds=None, flags=[], scam=[], lat=46.02, lon=7.75)
    assert flt.matches(ok, f, date(2026, 12, 1)) == []
    assert flt.matches(dict(ok, kind="room"), f, date(2026, 12, 1))          # wrong kind
    assert flt.matches(dict(ok, rent=2400), f, date(2026, 12, 1))            # 1200 each > 900
    assert flt.matches(dict(ok, lat=47.4, lon=8.5), f, date(2026, 12, 1))    # Zürich, far from Zermatt
    # unknown facts stay in
    assert flt.matches(dict(ok, rent=None), f, date(2026, 12, 1)) == []


def _search(conn, **filt):
    models.init_db(conn)
    return models.create_search(conn, "S", flt.to_dict(flt.from_dict(filt)))


def _item(n, **kw):
    return dict(title=f"Flat {n}", text=AD + f" Nr {n}", url=f"https://flatfox.ch/en/flat/x/{n}/", **kw)


P1 = "https://flatfox.ch/en/search/?query=zermatt&page=1"
P2 = "https://flatfox.ch/en/search/?page=2&query=zermatt"


def _send(conn, sid, items, page):
    for n in items:
        models.save_apartment(conn, **_item(n), search_id=sid, page=page)
    models.add_run_page(conn, sid, page)


def _finish(conn, sid):
    run = models.open_run(conn, sid)
    return models.finish_run(conn, run["id"], pages=models.run_pages(conn, run["id"]))


def test_rerun_marks_gone_not_deleted_and_revives(conn):
    sid = _search(conn)
    _send(conn, sid, (1, 2, 3), P1)
    models.start_run(conn, sid, "manual")
    _send(conn, sid, (1, 2, 4), P1)
    res = _finish(conn, sid)
    hits = models.search_hits(conn, sid)
    assert len(hits) == 4 and res["gone"] == 1                    # nothing deleted
    gone = [i for i, h in hits.items() if h["gone_at"]]
    models.start_run(conn, sid, "manual")
    _send(conn, sid, (3,), P1)                                    # reappears
    _finish(conn, sid)
    assert not models.search_hits(conn, sid)[gone[0]]["gone_at"]


def test_finish_only_judges_pages_that_were_sent(conn):
    sid = _search(conn)
    _send(conn, sid, (1, 2), P1)
    _send(conn, sid, (3, 4), P2)
    models.start_run(conn, sid, "manual")
    _send(conn, sid, (1,), P1)                    # page 2 never sent this time; flat 2 vanished from page 1
    res = _finish(conn, sid)
    hits = models.search_hits(conn, sid)
    gone = sorted(i for i, h in hits.items() if h["gone_at"])
    assert res["gone"] == 1 and res["unchecked"] == 2 and len(gone) == 1
    assert models.page_key(P1) == models.page_key("https://FLATFOX.ch/en/search/?page=1&query=zermatt#top")


def test_flats_without_a_page_are_never_judged_by_a_manual_finish(conn):
    sid = _search(conn)
    models.save_apartment(conn, title="Single", text=AD, url="https://homegate.ch/rent/1", search_id=sid)
    models.start_run(conn, sid, "manual")
    _send(conn, sid, (1,), P1)
    res = _finish(conn, sid)
    assert res["gone"] == 0 and res["unchecked"] == 1


def test_search_pages_and_flow(client):
    html = client.get("/apartments/search/new").get_data(as_text=True)
    assert "New search" in html and "Beds at least" in html
    r = client.post("/apartments/search/new", data={"name": "Zermatt winter", "kinds": ["flat", "studio"], "people": "2",
                                                      "rent_max_pp": "900", "town": "Zermatt", "radius_km": "20"},
                    follow_redirects=True)
    assert r.status_code == 200 and "Zermatt winter" in r.get_data(as_text=True)
    import re
    home = client.get("/apartments/").get_data(as_text=True)
    sid = int(re.findall(r"/search/(\d+)/rerun", home)[-1])
    assert "Past searches" in home and "Re-search" in home and "New search" in home
    assert client.post(f"/apartments/search/{sid}/rerun", follow_redirects=True).status_code == 200
    assert "Re-search open" in client.get(f"/apartments/?search={sid}").get_data(as_text=True)
    done = client.post(f"/apartments/search/{sid}/finish", follow_redirects=True).get_data(as_text=True)
    assert "Re-search finished" in done and "Re-search open" not in done
    assert client.get(f"/apartments/?search={sid}&tab=gone").status_code == 200
    assert client.post(f"/apartments/search/{sid}/delete", follow_redirects=True).status_code == 200


def test_import_registers_page_only_when_complete(client):
    items = [{"title": f"Flat {n}", "url": f"https://flatfox.ch/en/flat/x/{n}/", "text": AD} for n in (1, 2, 3)]
    client.post("/apartments/import", json={"items": items, "list": True, "complete": True, "page": P1})
    home = client.get("/apartments/").get_data(as_text=True)
    import re
    sid = int(re.findall(r"/search/(\d+)/rerun", home)[0])
    client.post(f"/apartments/search/{sid}/rerun")
    client.post("/apartments/import", json={"items": items[:2], "list": True, "complete": False, "page": P1})
    assert "from 0 results page" in client.get(f"/apartments/?search={sid}").get_data(as_text=True)
    client.post("/apartments/import", json={"items": items[:2], "list": True, "complete": True, "page": P1})
    html = client.get(f"/apartments/?search={sid}").get_data(as_text=True)
    assert "from 1 results page" in html
    done = client.post(f"/apartments/search/{sid}/finish", follow_redirects=True).get_data(as_text=True)
    assert "1 no longer listed" in done


def test_find_page_says_which_sources_are_manual(client):
    html = client.get("/apartments/find").get_data(as_text=True)
    assert "Automatic" in html and "Manual" in html and "none yet" in html
    assert all(s["mode"] == "manual" for s in sites.modes()["manual"]) and not sites.modes()["auto"]


def test_runner_failed_source_does_not_mark_gone(conn):
    sid = _search(conn)
    models.save_apartment(conn, **_item(1), search_id=sid)

    class Broken(sites.AutoSource):
        id, name = "flatfox", "Flatfox"

        def fetch(self, filters):
            raise RuntimeError("blocked")

    db = conn.execute("PRAGMA database_list").fetchone()[2]
    runner.reset()
    runner.start(db, sid, auto=[Broken()])
    runner.wait()
    assert not any(h["gone_at"] for h in models.search_hits(conn, sid).values())
    assert runner.snapshot()["sources"][0]["status"] == "error"


def test_runner_working_source_marks_missing_flats_gone(conn):
    sid = _search(conn)
    for n in (1, 2):
        models.save_apartment(conn, **_item(n), search_id=sid)

    class Good(sites.AutoSource):
        id, name = "flatfox", "Flatfox"

        def fetch(self, filters):
            return [_item(1)]

    db = conn.execute("PRAGMA database_list").fetchone()[2]
    runner.reset()
    runner.start(db, sid, auto=[Good()])
    runner.wait()
    assert sum(1 for h in models.search_hits(conn, sid).values() if h["gone_at"]) == 1
