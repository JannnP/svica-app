"""Matcher v2: hard requirements always win, Good needs real entry-level evidence.
Cases A-C are real ads the user saw wrongly sorted (2026-11-26)."""
from modules.jobs.matcher import score
from modules.jobs.models import Listing


def ad(text, title="Job", source="t", **kw):
    return Listing(source=source, source_id="1", title=title, company="C", location="Zürich",
                   canton="ZH", text=text, url="http://x", **kw)


def problems(r):
    return [x.phrase for x in r.reasons if x.effect == "problem"]


CASE_A = """Sales Business Analyst
Our client, a globally recognised fashion and lifestyle company, is looking for a Sales Business Analyst in Geneva.
Job Description
Analyse sales data and build dashboards for the commercial teams.
The Successful Applicant
Degree in Business, Economics, Analytics, Data Science or related field
Experience in Business Intelligence, Analytics or Reporting
Advanced Power BI skills
Experience with Dataiku and Databricks
Fluent English required
What's on Offer
Valuable experience within a globally recognised fashion and lifestyle company
Competitive salary and hybrid working."""

CASE_B = """Application Support Specialist IT / Finance
Your tasks
Support our users with the finance applications and handle tickets.
What we expect from you
You have experience supporting business applications, ideally in an ERP environment
You have completed an education in IT, business informatics, finance or a comparable field
You have excellent written and spoken German and English skills (C1)
What we offer
A modern workplace in a friendly team."""

CASE_C = """Logistics Specialist (a)
Michael Page is looking for a Logistics Specialist in Zug.
Description
Coordinate shipments and suppliers.
Profile
Master's degree in logistics or supply chain
5+ years of experience in logistics
Experience in the pharma industry would be an advantage
Job Offer
Attractive package."""


def test_case_a_business_analyst_is_hidden():
    r = score(ad(CASE_A, title="Sales Business Analyst"), set())
    assert r.bucket == "hidden"
    p = " | ".join(problems(r))
    assert "Skilled role: analyst" in p.lower() or "skilled role: analyst" in p.lower()
    assert "Degree in Business, Economics" in p
    assert "Advanced Power BI skills" in p
    # the offer section never counts as a requirement
    assert "Valuable experience" not in p


def test_case_b_application_support_is_hidden():
    r = score(ad(CASE_B, title="Application Support Specialist IT / Finance"), set())
    assert r.bucket == "hidden"
    p = " | ".join(problems(r))
    assert "You have experience supporting business applications" in p
    assert "completed an education in IT" in p
    assert "German and English skills (C1)" in p


def test_case_c_logistics_specialist_is_hidden():
    r = score(ad(CASE_C, title="Logistics Specialist (a)"), set())
    assert r.bucket == "hidden"
    p = " | ".join(problems(r)).lower()
    assert "5+ years of experience" in p and "master's degree" in p
    ok = [x.phrase.lower() for x in r.reasons if x.effect == "ok"]
    assert any("would be an advantage" in x for x in ok)


def test_hidden_chip_shows_the_requirement_line_trimmed():
    long_line = "Degree in Business, Economics, Analytics, Data Science, Mathematics, Statistics or any other closely related field"
    r = score(ad("Your profile\n" + long_line + "\nEnglish speaking team.", title="Room attendant"), set())
    chip = next(x.phrase for x in r.reasons if x.effect == "problem")
    assert chip.startswith("Degree in Business") and len(chip) <= 81


def test_room_attendant_no_experience_is_good():
    r = score(ad("We are hiring for the winter season. Room attendant, no experience needed, "
                 "English speaking team, German is a plus.", title="Room attendant"), set())
    assert r.bucket == "good"


def test_kitchen_helper_with_experience_advantage_is_good():
    r = score(ad("We are looking for a kitchen helper for our restaurant in Zermatt. "
                 "Experience in a kitchen is an advantage. You will wash dishes and help prepare food.",
                 title="Kitchen helper"), set())
    assert r.bucket == "good"


def test_waiter_minimum_two_years_is_hidden():
    r = score(ad("Waiter, minimum 2 years experience. English speaking team.", title="Waiter"), set())
    assert r.bucket == "hidden"


def test_offer_section_experience_is_not_a_requirement():
    r = score(ad("Room attendant wanted. No experience needed. English speaking team.\n"
                 "What we offer: great experience in a 5-star hotel and 2 years of growth.",
                 title="Room attendant"), set())
    assert r.bucket != "hidden"


def test_german_cleaner_a2_no_experience_is_good():
    r = score(ad("Reinigungsmitarbeiter gesucht. Deutschkenntnisse A2, keine Erfahrung nötig.",
                 title="Reinigungsmitarbeiter"), set())
    assert r.bucket == "good"


def test_mixed_signals_are_now_hidden():
    r = score(ad("At least 2 years of experience. Beginners welcome. English speaking.", title="Waiter"), set())
    assert r.bucket == "hidden"


def test_skilled_title_is_hidden_even_with_beginner_phrase():
    r = score(ad("No experience needed. English speaking team.", title="Assistant Housekeeping Manager"), set())
    assert r.bucket == "hidden"
    assert any(p.lower().startswith("skilled role") for p in problems(r))


def test_entry_title_needed_for_good():
    # English, nothing required, but nothing says it is an entry-level job
    r = score(ad("We are looking for a person to join our office team. English speaking.", title="Office assistant"), set())
    assert r.bucket == "possible"


def test_softened_experience_alone_is_not_positive_evidence():
    r = score(ad("Experience is a plus. English speaking team.", title="Office assistant"), set())
    assert r.bucket == "possible"


def test_cefr_level_applies_to_every_language_in_the_clause():
    r = score(ad("Your profile\nGerman and English (B2)\nNo experience needed.", title="Kitchen helper"), set())
    assert r.bucket == "hidden"


def test_german_adjectives_are_hard():
    for line in ("Sehr gute Deutschkenntnisse", "Fliessend Deutsch", "Verhandlungssicheres Deutsch",
                 "Allemand courant", "Einwandfreies Deutsch in Wort und Schrift"):
        r = score(ad(f"Kitchen helper wanted. {line}. No experience needed. English speaking team.",
                     title="Kitchen helper"), set())
        assert r.bucket == "hidden", line


def test_french_above_a1_is_hard():
    for line in ("Français courant", "French B1", "Bonne maîtrise du français", "French required"):
        r = score(ad(f"Cleaner wanted. {line}. No experience needed. English speaking team.", title="Cleaner"), set())
        assert r.bucket == "hidden", line


def test_education_words_are_hard():
    for line in ("Abgeschlossene Ausbildung als Koch", "CFC de cuisinier", "Bachelor degree",
                 "Completed apprenticeship", "Lehre EFZ", "Diplôme exigé", "Studium an einer Hochschule"):
        r = score(ad(f"Your profile\n{line}\nNo experience needed. English speaking team.", title="Kitchen helper"), set())
        assert r.bucket == "hidden", line


def test_softened_education_is_ok():
    r = score(ad("Kitchen helper wanted. A completed apprenticeship is an advantage. No experience needed. "
                 "English speaking team.", title="Kitchen helper"), set())
    assert r.bucket == "good"


def test_ideally_only_softens_its_own_clause():
    r = score(ad("You bring SAP knowledge, ideally with a basic course. English speaking team.",
                 title="Warehouse worker"), set())
    assert r.bucket == "hidden"
    r2 = score(ad("No experience needed. Ideally you have worked with SAP before. English speaking team.",
                  title="Warehouse worker"), set())
    assert r2.bucket == "good"


def test_company_self_description_is_not_a_requirement():
    r = score(ad("We are a family hotel with 30 years of experience in hospitality. "
                 "Kitchen helper, no experience needed. English speaking team.", title="Kitchen helper"), set())
    assert r.bucket == "good"


def test_guest_experience_wording_is_not_a_requirement():
    r = score(ad("Your profile\nYou love creating a memorable guest experience\nNo experience needed\n"
                 "English speaking team", title="Waiter"), set())
    assert r.bucket == "good"


def test_jobroom_experience_field_is_hard_without_no_experience_phrase():
    text = "Wir suchen eine Küchenhilfe. English speaking team.\n[Job-Room experience field] More than 1 year of experience."
    r = score(ad(text, title="Küchenhilfe"), set())     # "more than 1 year" in an entry-level job: Long shot, not hidden
    assert r.bucket == "possible" and any(x.group == "experience" and x.effect == "cap" for x in r.reasons)
    assert score(ad(text.replace("1 year", "3 years"), title="Küchenhilfe"), set()).bucket == "hidden"
    text2 = text.replace("English speaking team.", "English speaking team. Keine Erfahrung nötig.")
    assert score(ad(text2, title="Küchenhilfe"), set()).bucket == "good"


def test_jobroom_language_field_after_offer_section_still_counts():
    text = ("Kitchen helper. No experience needed. English speaking team.\nWe offer\nFree meals.\n"
            "[Job-Room language field] fluent German required.")
    assert score(ad(text, title="Kitchen helper"), set()).bucket == "hidden"


def test_list_preview_is_low_confidence_and_not_good():
    r = score(ad("Kitchen helper · Zermatt · No experience needed · English", title="Kitchen helper",
                 source="jobsch"), set())
    assert r.confidence == "low" and r.bucket == "possible"
    assert any(x.phrase.startswith("Preview only") for x in r.reasons)


def test_ticked_experience_skill_counts_as_ok():
    text = "Your profile\nKitchen experience required\nEnglish speaking team."
    assert score(ad(text, title="Kitchen helper"), set()).bucket == "hidden"
    assert score(ad(text, title="Kitchen helper"), {"kitchen"}).bucket == "good"
