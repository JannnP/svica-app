from modules.jobs.matcher import score
from modules.jobs.models import (Listing, init_db, list_listings, mark_all_seen, set_status,
                                 upsert_listing)
from modules.jobs.regions import distance_km, resolve_place


def mk(sid="1", canton="ZH", text="English speaking team. No experience needed."):
    return Listing("jobroom", sid, "Helper", "Co", "Zürich", canton, text, "http://x")


def test_upsert_twice_keeps_one_row_and_status(conn):
    init_db(conn)
    lst = mk()
    lid = upsert_listing(conn, lst, score(lst, set()))
    set_status(conn, lid, "saved")
    mark_all_seen(conn)
    lid2 = upsert_listing(conn, lst, score(lst, set()))
    rows = list_listings(conn)
    assert lid == lid2
    assert len(rows) == 1
    assert rows[0]["status"] == "saved"
    assert rows[0]["is_new"] == 0


def test_unknown_canton_kept_when_filtering(conn):
    init_db(conn)
    for sid, canton in (("1", "ZH"), ("2", "GE"), ("3", None)):
        lst = mk(sid, canton)
        upsert_listing(conn, lst, score(lst, set()))
    ids = {r["source_id"] for r in list_listings(conn, cantons={"ZH"})}
    assert ids == {"1", "3"}
    assert len(list_listings(conn, cantons=None)) == 3


def test_not_for_me_hidden_by_default(conn):
    init_db(conn)
    lst = mk()
    lid = upsert_listing(conn, lst, score(lst, set()))
    set_status(conn, lid, "not_for_me")
    assert list_listings(conn) == []
    assert len(list_listings(conn, status="not_for_me")) == 1


def test_resolve_place():
    assert resolve_place("Biel/Bienne BE")[1] == "BE"
    assert resolve_place("Zermatt")[1] == "VS"
    assert resolve_place("1950 Sion")[0] == "Sion"
    assert resolve_place("Geneva, Switzerland")[1] == "GE"
    assert resolve_place("Somewhere 4000 XY") == (None, None, None, None)
    assert resolve_place("Region Oberaargau, BE")[1] == "BE"


def test_distance():
    zrh = resolve_place("Zürich")
    bern = resolve_place("Bern")
    d = distance_km(zrh[2], zrh[3], bern[2], bern[3])
    assert 90 < d < 105
