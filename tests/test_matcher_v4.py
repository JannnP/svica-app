"""Requirement detection fixes found with the real-ad test set (tests/realset, 2026-11-29) and the chance ranking."""
from modules.jobs.matcher import normalise, score
from modules.jobs.models import Listing
from modules.jobs.regions import resolve_place
from tests.realset.evaluate import evaluate


def ad(text, title="Job", canton="ZH", **kw):
    return Listing(source="jobroom", source_id="1", title=title, company="C", location="Zürich", canton=canton,
                   text=text, url="http://x", **kw)


def problems(r):
    return [x.phrase for x in r.reasons if x.effect == "problem"]


# --- requirements that slipped through ----------------------------------------------------

def test_offer_section_ends_at_an_unknown_heading():
    # Nestlé lab ad: "Benefits" (offer) and then headings the word lists did not know
    text = ("Benefits\n- Flexible Arbeitszeiten\n- 13. Monatslohn\n\nKurzüberblick Position\nWir suchen eine Person.\n\n"
            "Das macht Sie erfolgreich\n- Abgeschlossene Ausbildung als Biologielaborant/in EFZ\n"
            "- Sehr gute Deutschkenntnisse")
    assert score(ad(text, title="Mitarbeiter Labor"), set()).bucket == "hidden"


def test_heading_running_into_the_text_is_found():
    text = ("Das erwartet dich Du bist im Alltag bei unseren Klient:innen im Einsatz. Das bringst du mit Ausbildung als "
            "Fachfrau Hauswirtschaft oder eine vergleichbare Ausbildung.")
    assert score(ad(text, title="Mitarbeiter:in Hauswirtschaft"), set()).bucket == "hidden"


def test_skilled_titles_added():
    for title in ("Laborant:in Mikrobiologie", "Automobil-Mechatroniker", "Pflege, die verbindet – Ihre Chance als FaGe",
                  "Technical Intern CASE", "Internship HR Services", "Mitarbeiter:in Hauswirtschaft / Stv. Teamleitung",
                  "Fahrlehrer/in Schwerverkehr", "Driver C/E - Special Transports", "Koch/Köchin Restaurant"):
        assert score(ad("Wir freuen uns auf Sie. English speaking team.", title=title), set()).bucket == "hidden", title


def test_cook_title_is_fine_when_career_changers_are_welcome():
    text = "Anforderungen\n- Quereinsteiger:innen sind willkommen\n- Deutschkenntnisse auf A2-Niveau"
    assert score(ad(text, title="Sushi-Koch/Köchin 60-80%"), set()).bucket == "good"


def test_joinery_helper_is_not_a_joiner():
    r = score(ad("No experience needed. English speaking team.", title="Betriebsmitarbeiter Allrounder Schreinerei"),
              set())
    assert not any("Skilled role" in p for p in problems(r))


def test_german_no_problem_means_good_german():
    text = "Anforderungen\n- Deutsch ist für dich kein Problem, du sprichst und schreibst gut"
    assert score(ad(text, title="Produktionsmitarbeiter"), set()).bucket == "hidden"


def test_experienced_workers_wanted_in_the_intro():
    text = ("Für unseren Kunden suchen wir mehrere erfahrene Bauarbeiter Hoch- und Tiefbau.\n### Anforderung ###\n"
            "* Erfahrung als Maurer, Schaler oder Bauarbeiter\n* Verständigung in Deutsch von Vorteil")
    assert score(ad(text, title="Bauarbeiter (m/w/d)"), set()).bucket == "hidden"


def test_german_level_field_does_not_rescue_an_italian_ad():
    text = ("Requisiti:\n- lavori in modo accurato, affidabile e autonomo.\n- parli bene l'italiano. Il tedesco e "
            "l'inglese sono un vantaggio.\n[Job-Room language field] German A2.")
    r = score(ad(text, title="Impiegata di pulizie", canton="TI"), set())
    assert r.bucket == "hidden"


def test_student_and_degree_wording():
    assert score(ad("Requirements\n* Student in chemistry or a related field", title="Lab helper"), set()).bucket == "hidden"
    # "a high degree of" and "SAP master data" are not degrees
    r = score(ad("Your profile\nYou bring a high degree of reliability. No experience needed. English is enough.",
                 title="Kitchen helper"), set())
    assert r.bucket == "good"


# --- requirements that were wrongly found ---------------------------------------------------

def test_list_ending_in_a_plus_softens_the_whole_list():
    for line in ("Erfahrung in Wäschepflege, Bügeln und Kochen ist von Vorteil",
                 "Expérience dans un poste similaire, un atout",
                 "Berufserfahrung in der Produktion, Verpackung oder Lebensmittelbranche von Vorteil",
                 "Verkaufserfahrung ist schön, aber kein Muss"):
        r = score(ad(f"Your profile\n{line}\nEnglish speaking team. No experience needed.", title="Kitchen helper"), set())
        assert r.bucket == "good", line


def test_list_ending_in_other_languages_a_plus_keeps_german_hard():
    r = score(ad("Your profile\nGute Deutschkenntnisse, weitere Sprachen von Vorteil", title="Kitchen helper"), set())
    # "Gute Deutschkenntnisse" for a kitchen helper: not rescued by the "plus" that belongs to other languages,
    # but a Long shot with the reason shown rather than a wall; for a job with customers it stays hidden
    assert r.bucket == "possible" and any(x.group == "language" and x.effect == "cap" for x in r.reasons)
    r = score(ad("Your profile\nGute Deutschkenntnisse, weitere Sprachen von Vorteil", title="Waiter"), set())
    assert r.bucket == "hidden"


def test_years_stay_hard_even_in_a_soft_list():
    r = score(ad("Your profile\nMehrjährige Berufserfahrung, SAP-Kenntnisse von Vorteil", title="Kitchen helper"), set())
    assert r.bucket == "hidden"


def test_ideally_with_a_comma_still_softens():
    r = score(ad("Your profile\nIdeally, you have completed training in service. No experience needed. English is enough.",
                 title="Waiter"), set())
    assert r.bucket == "good"


def test_english_or_german_is_enough():
    for line in ("Good English or German skills", "Sehr gute Deutsch- und/oder Englischkenntnisse zwingend erforderlich"):
        r = score(ad(f"Your profile\n{line}\nNo experience needed.", title="Kitchen Assistant"), set())
        assert r.bucket == "good", line


def test_without_certificate_is_not_a_requirement():
    r = score(ad("Kategorie: Betreuerinnen ohne Fachausweis / Nannys. Keine Erfahrung nötig. English is enough.",
                 title="Aushilfe"), set())
    assert r.bucket == "good"


def test_application_documents_line_is_not_a_requirement():
    r = score(ad("No experience needed. English is enough.\nNous nous réjouissons de recevoir votre dossier complet "
                 "(CV, certificats de travail, diplômes).", title="Kitchen helper"), set())
    assert r.bucket == "good"


def test_new_beginner_wording():
    for line in ("Auch Berufseinsteiger/innen ohne bisherige Erfahrung sind willkommen",
                 "Berufserfahrung im Versicherungsbereich ist nicht erforderlich",
                 "Tu n'as pas besoin d'expérience dans la restauration",
                 "Der perfekte Zeitpunkt, um Berufserfahrung zu sammeln"):
        r = score(ad(f"Your profile\n{line}\nEnglish is enough.", title="Helper"), set())
        assert r.bucket == "good", line


def test_mojibake_is_repaired():
    assert normalise("formation jugÃ©e Ã©quivalente") == "formation jugée équivalente"


def test_gender_suffix_is_not_english():
    r = score(ad("Details zum Vertrag\n\nUnbefristeter Arbeitsvertrag\n\nSo bald wie möglich",
                 title="Bauarbeiter:in Spezialtiefbau"), set())
    assert r.ad_language != "en"


def test_company_suffix_ag_is_not_aargau():
    assert resolve_place("Für MANPOWER AG suchen wir")[1] is None
    assert resolve_place("Wohlen AG")[1] == "AG"
    assert resolve_place("Region Mellingen (AG)")[1] == "AG"


# --- chance ranking -------------------------------------------------------------------------

def test_possible_ads_get_a_tier_and_notes():
    r = score(ad("Wir suchen eine Reinigungskraft. Erfahrung in der Reinigung von Vorteil.",
                 title="Reinigungsmitarbeiter:in"), set())
    assert r.bucket == "possible"
    assert r.tier in ("likely", "maybe", "long_shot") and 0 < r.likelihood < 100
    assert r.notes


def test_good_ads_rank_above_possible_ones():
    good = score(ad("No experience needed. English speaking team.", title="Kitchen helper"), set())
    maybe = score(ad("Wir suchen eine Reinigungskraft.", title="Reinigungsmitarbeiter:in"), set())
    assert good.bucket == "good" and good.tier == "good"
    assert good.likelihood > maybe.likelihood


def test_almost_no_chance_moves_to_hidden():
    r = score(ad("Wir suchen eine engagierte Persönlichkeit für unsere Kundschaft.", title="Pflege mit Herz"), set())
    assert r.bucket == "hidden"
    assert any(p.startswith("Very unlikely") for p in problems(r))


def test_hidden_ads_have_no_tier():
    r = score(ad("Your profile\nMaster's degree in finance", title="Analyst"), set())
    assert r.bucket == "hidden" and r.tier == "" and r.likelihood == 0


# --- the labelled real-ad test set ------------------------------------------------------------

def test_real_ad_test_set():
    import pytest
    from tests.realset.load import RAW
    if not RAW.is_dir() or not any(RAW.glob("*.json")):
        pytest.skip("real-ad test set not downloaded (python -m tests.realset.fetch_realset)")
    s = evaluate()
    assert s["total"] >= 800
    assert s["out_shown"] == 0, "an out-of-reach real ad is shown as Good/Possible: run python -m tests.realset.review --wrong"
    assert s["in_hidden"] <= 1, "a reachable real ad is Hidden: run python -m tests.realset.review --wrong"
    assert s["in_tier_ok"] >= s["in_total"] - 2
