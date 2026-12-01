"""Soft requirements: what used to hide an ad now makes it a Long shot with the reason shown, where the job allows it."""
import pytest

from modules.jobs.matcher import score
from modules.jobs.models import Listing


def ad(title, text, canton="ZH", **extra):
    return Listing("t", "1", title, "Co", "", canton, text, "http://x", extra=extra)


def reasons(r, effect):
    return [x.phrase for x in r.reasons if x.effect == effect]


def test_generic_experience_in_an_entry_level_job_is_unclear_not_a_wall():
    r = score(ad("Küchenhilfe", "Ihr Profil:\n- Erfahrung in der Gastronomie\n- Deutschkenntnisse A2"), set())
    assert r.bucket == "possible" and r.tier in ("long_shot", "maybe")
    assert reasons(r, "cap") and not reasons(r, "problem")


@pytest.mark.parametrize("line", ["mind. 2 Jahre Erfahrung im Lager", "Mehrjährige Erfahrung", "Erfahrung ist erforderlich",
                                  "Wir suchen erfahrene Lagermitarbeiter"])
def test_years_and_must_wording_stay_hard(line):
    assert score(ad("Lagermitarbeiter", f"Ihr Profil:\n- {line}"), set()).bucket == "hidden"


def test_generic_experience_stays_hard_for_a_job_that_is_not_entry_level():
    assert score(ad("Teamleiter Lager", "Ihr Profil:\n- Erfahrung im Lager\n- Deutschkenntnisse A2"), set()).bucket == "hidden"


@pytest.mark.parametrize("line,title,bucket", [
    ("Gute Deutschkenntnisse", "Reinigungsmitarbeiter", "possible"),     # little talking: a long shot
    ("Deutsch B1 erforderlich", "Küchenhilfe", "possible"),
    ("Gute Deutschkenntnisse", "Servicemitarbeiter", "hidden"),          # customers: stays out of reach
    ("Fliessende Deutschkenntnisse", "Reinigungsmitarbeiter", "hidden"),
    ("Deutsch B2", "Reinigungsmitarbeiter", "hidden"),
    ("Deutsch ist für dich kein Problem, du sprichst und schreibst gut", "Reinigungsmitarbeiter", "hidden"),
])
def test_german_beyond_a2_is_soft_only_where_little_talking_is_needed(line, title, bucket):
    assert score(ad(title, f"Ihr Profil:\n- {line}"), set()).bucket == bucket


def test_plain_french_mention_in_a_german_ad_is_a_long_shot():
    r = score(ad("Küchenhilfe", "Ihr Profil:\n- Französischkenntnisse\n- Keine Erfahrung nötig", canton="BE"), set())
    assert r.bucket == "possible" and "Französischkenntnisse" in " ".join(reasons(r, "cap"))
    strong = score(ad("Küchenhilfe", "Ihr Profil:\n- Gute Französischkenntnisse\n- Keine Erfahrung nötig", canton="BE"), set())
    assert strong.bucket == "hidden"


def test_whatsapp_alone_is_a_note_not_a_scam():
    r = score(ad("Housekeeping Mitarbeiter", "Wir suchen Housekeeping. Bewerbung per WhatsApp. Keine Erfahrung nötig."), set())
    assert not r.scam_flags and r.bucket == "possible"      # visible, but not a Good match until the employer is checked
    assert any("WhatsApp" in n for n in r.notes)
    bad = score(ad("Housekeeping Mitarbeiter", "Bewerbung per WhatsApp. Anmeldegebühr CHF 200. Keine Erfahrung nötig."), set())
    assert bad.scam_flags and bad.bucket != "good"


def test_job_room_elementary_group_counts_as_entry_level_evidence():
    text = "Ihr Profil:\n- Zuverlässigkeit\n- Keine Erfahrung nötig"
    without = score(ad("Mitarbeiter/in Gartencenter", text), set())
    with_group = score(ad("Mitarbeiter/in Gartencenter", text, isco="962"), set())
    assert with_group.likelihood > without.likelihood
    assert any("elementary" in x.phrase for x in with_group.reasons)
    # a skilled title is not rescued by the group
    assert score(ad("Teamleiter Lager", text, isco="933"), set()).bucket == "hidden"


def test_german_ad_for_little_talking_job_saying_no_experience_is_good():
    r = score(ad("Lagermitarbeiter", "Aufgaben: Waren kommissionieren. Ihr Profil:\n- Keine Erfahrung nötig, wir arbeiten Sie ein\n"
                 "- Zuverlässigkeit\nWir bieten: Temporärstelle, Stundenlohn und einen sicheren Arbeitsplatz im Team."), set())
    assert r.bucket == "good"
    c = score(ad("Verkäufer/in Aushilfe", "Keine Erfahrung nötig, wir arbeiten Sie ein. Wir bieten Personalrabatt."), set())
    assert c.bucket == "possible"      # customers: German still unknown


def test_the_ad_language_cap_only_pardoned_for_little_talking():
    text = "Keine Erfahrung nötig. Kundenkontakt am Empfang."
    assert score(ad("Rezeptionist", text), set()).bucket != "good"
