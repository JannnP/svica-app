from datetime import date

import pytest

from modules.jobs.facts import chips, extract, pay_label, salary_from_jsonld
from modules.jobs.models import Listing
from modules.jobs.matcher import score
from modules.jobs.sources.jobroom import parse_item

TODAY = date(2026, 12, 1)


def f(text, title="Mitarbeiter", hints=None):
    return extract(title, text, hints, TODAY)


@pytest.mark.parametrize("text,value", [
    ("Wir bieten: Personalunterkunft vorhanden.", "offered"),
    ("Kost und Logis im Haus.", "offered"),
    ("Zimmer im Personalhaus zur Verfügung.", "offered"),
    ("Logement du personnel à disposition.", "offered"),
    ("Nous offrons le logement et le repas (logé nourri).", "offered"),
    ("Staff accommodation is provided at a reduced rate.", "paid"),
    ("Unterkunft gegen Entgelt möglich.", "paid"),
    ("Eine Unterkunft ist auf Anfrage möglich.", "possible"),
    ("Accommodation available on request.", "possible"),
    ("Keine Unterkunft vorhanden, Sie organisieren sich selbst.", "none"),
])
def test_housing(text, value):
    assert f(text)["housing"]["value"] == value


@pytest.mark.parametrize("text", [
    "Reinigung von Wohnungen und Zimmern.",              # housekeeping of flats is not staff housing
    "Erfahrung in der Logistik und im Lager.",           # Logistik is not Logis
    "Sie suchen eine Unterkunft? Wir helfen nicht.",     # the candidate looking, not the employer offering
    "Wir sind ein Unterkunftsbetrieb in Zermatt.",
    "Zimmermädchen: Zimmer reinigen und Betten machen.",
])
def test_housing_not_mistaken(text):
    assert "housing" not in f(text)


def test_housing_negative_wins_over_vague_wording():
    assert f("Unterkunft: nicht vorhanden. Wohnungssuche selbst.")["housing"]["value"] == "none"


def test_contract_seasonal_beats_the_rest():
    c = f("Saisonstelle von Dezember bis April, befristet, Stundenlohn.")["contract"]
    assert c["value"] == "seasonal" and set(c["all"]) == {"seasonal", "on_call", "temporary"}


def test_unbefristet_is_permanent_not_temporary():
    c = f("Unbefristete Festanstellung.")["contract"]
    assert c["value"] == "permanent" and c["all"] == ["permanent"]


def test_workload_and_start():
    r = f("Pensum 60-100%. Eintritt per 01.01.2027.")
    assert r["workload"] == {"min": 60, "max": 100, "source": "text"}
    assert r["start"]["value"] == "2027-01-01"
    assert f("Arbeitsbeginn ab sofort.")["start"]["value"] == "now"
    assert f("Start: ab Januar 2027")["start"]["value"] == "2027-01"
    assert f("per 15. Februar")["start"]["value"] == "2027-02-15"   # no year: the next February


def test_full_time_default_only_when_alone():
    assert f("Vollzeit")["workload"]["min"] == 100
    assert "workload" not in f("Vollzeit oder Teilzeit")


@pytest.mark.parametrize("text,lo,hi,unit", [
    ("Stundenlohn: CHF 22.50", 22.5, 22.5, "hour"),
    ("Lohn CHF 21.00 - 24.00 pro Stunde", 21, 24, "hour"),
    ("Salary: CHF 4'200 per month", 4200, 4200, "month"),
    ("Monatslohn ab Fr. 3800.-", 3800, 3800, "month"),
    ("Jahresgehalt CHF 52'000", 52000, 52000, "year"),
])
def test_pay_found(text, lo, hi, unit):
    p = f(text)["pay"]
    assert (p["min"], p["max"], p["unit"]) == (lo, hi, unit)


@pytest.mark.parametrize("text", [
    "Anmeldegebühr CHF 150.",                    # a fee, not pay
    "Unser Umsatz beträgt CHF 25'000'000.",
    "Mitarbeiterrabatt von CHF 20.",
    "Wir sind seit 1990 am Markt.",
])
def test_pay_not_mistaken(text):
    assert "pay" not in f(text)


def test_residence_permit_and_swiss_only():
    assert f("Wohnsitz in der Schweiz erforderlich.")["residence"]["value"] == "switzerland"
    assert f("Wohnsitz im Kanton Wallis.")["residence"]["value"] == "local"
    assert f("Gültige Arbeitsbewilligung (Ausweis B, C oder CH).")["permit"]["value"] == "asked"
    assert f("Ausweis B, C oder EU/EFTA-Bürger willkommen.")["permit"]["value"] == "eu_ok"
    r = f("Nur für Schweizer Bürger.")
    assert r["swiss_only"] is True and "permit" not in r
    assert "swiss_only" not in f("Die Schweizer Schokolade ist weltberühmt.")


def test_site_fields_win_over_wording():
    r = f("Pensum 20%.", hints={"workload_min": 60, "workload_max": 100, "permanent": True, "start_date": "2026-12-15"})
    assert r["workload"]["source"] == "field" and r["workload"]["min"] == 60
    assert r["contract"]["value"] == "permanent" and r["start"] == {"value": "2026-12-15", "source": "field"}


def test_salary_from_jsonld():
    ok = {"@type": "MonetaryAmount", "currency": "CHF",
          "value": {"@type": "QuantitativeValue", "minValue": 22, "maxValue": 25, "unitText": "HOUR"}}
    assert salary_from_jsonld(ok) == {"min": 22.0, "max": 25.0, "unit": "hour"}
    assert salary_from_jsonld({**ok, "currency": "EUR"}) is None
    assert salary_from_jsonld({"value": {"value": 3, "unitText": "HOUR"}}) is None   # placeholder 3 CHF/h


def test_chips_text():
    r = f("Personalunterkunft. Pensum 80%. Stundenlohn CHF 23. Saison.")
    labels = [c["label"] for c in chips(r)]
    assert labels[:4] == ["Housing offered", "Seasonal", "80%", "CHF 23/h"] or "CHF 23/h" in labels
    assert pay_label({"min": 22.5, "max": 22.5, "unit": "hour"}) == "CHF 22.50/h"
    assert pay_label({"min": 4200, "max": 4500, "unit": "month"}) == "CHF 4'200-4'500/month"


def test_jobroom_fields_reach_facts():
    item = {"jobAdvertisement": {"id": "x", "jobContent": {
        "jobDescriptions": [{"languageIsoCode": "en", "title": "Cleaner", "description": "Cleaning rooms in a hotel."}],
        "location": {"city": "Zermatt", "cantonCode": "VS"},
        "employment": {"startDate": "2026-12-10", "immediately": False, "permanent": False, "shortEmployment": True,
                       "workloadPercentageMin": "60", "workloadPercentageMax": "100"}},
        "publication": {"startDate": "2026-11-26", "endDate": "2026-12-26"}}}
    lst = parse_item(item)
    r = score(lst, set()).facts
    assert r["workload"]["min"] == 60 and r["contract"]["value"] == "temporary" and r["start"]["value"] == "2026-12-10"
    assert r["expires"] == "2026-12-26"


def test_facts_survive_a_rescore(conn):
    from modules.jobs.models import init_db, list_listings
    from modules.jobs.scan import rescore_all, store_listings

    init_db(conn)
    lst = Listing("jobroom", "z", "Cleaner", "Hotel", "Zermatt", "VS", "English speaking. No experience needed. Cleaning.",
                  "http://z", extra={"workload_min": 60, "workload_max": 100})
    store_listings(conn, [lst], set())
    rescore_all(conn, set())
    assert list_listings(conn)[0]["facts"]["workload"]["min"] == 60
