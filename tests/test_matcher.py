from modules.jobs.matcher import detect_language, score
from modules.jobs.models import Listing


def ad(text, title="Job", **kw):
    return Listing(source="t", source_id="1", title=title, company="C", location="Zürich",
                   canton="ZH", text=text, url="http://x", **kw)


def phrases(result, effect):
    return [r.phrase.lower() for r in result.reasons if r.effect == effect]


def test_detect_language():
    assert detect_language("We are looking for a motivated person to join our team and you will work with us") == "en"
    assert detect_language("Wir suchen eine motivierte Person für unser Team und Sie arbeiten mit uns") == "de"
    assert detect_language("Nous recherchons une personne motivée pour notre équipe et vous travaillerez avec nous") == "fr"


def test_english_no_experience_is_good_high():
    r = score(ad("Kitchen helper. No experience needed. English speaking team. We are looking for you."), set())
    assert r.bucket == "good"
    assert r.confidence == "high"
    assert "no experience needed" in phrases(r, "ok")


def test_fluent_german_and_years_is_hidden():
    r = score(ad("Wir suchen Sie. Fliessend Deutsch und mehrjährige Erfahrung sind Voraussetzung."), set())
    assert r.bucket == "hidden"


def test_german_advantage_not_required_but_german_ad_capped():
    r = score(ad("Wir suchen Sie für unser Team. Deutsch von Vorteil. Quereinsteiger willkommen."), set())
    assert r.bucket == "possible"
    assert any("deutsch von vorteil" in p for p in phrases(r, "ok"))
    assert not phrases(r, "problem")


def test_german_ad_with_english_enough_is_good():
    r = score(ad("Wir suchen Sie für unser Team. Deutsch von Vorteil, English is enough. Quereinsteiger willkommen."), set())
    assert r.bucket == "good"


def test_german_b1_required_is_hidden():
    r = score(ad("We are looking for a cleaner. German B1 required. No experience needed."), set())
    assert r.bucket == "hidden"
    assert any("b1" in p for p in phrases(r, "problem"))


def test_german_a2_is_ok():
    r = score(ad("We are looking for a cleaner. German level A2 is enough. No experience needed."), set())
    assert r.bucket == "good"


def test_deutschkenntnisse_b2_is_hidden():
    r = score(ad("Sie bringen Deutschkenntnisse auf Niveau B2 mit. Quereinsteiger willkommen."), set())
    assert r.bucket == "hidden"


def test_french_ad_without_english_is_hidden():
    # the user speaks no French: an ad written in French that never says English is enough needs French
    r = score(ad("Nous recherchons une personne motivée pour notre équipe. Débutant accepté, sans expérience."), set())
    assert r.bucket == "hidden"
    assert r.ad_language == "fr"
    assert "Ad is in French: French almost certainly needed" in phrases(r, "problem")[0].capitalize() or \
        any(x.phrase == "Ad is in French: French almost certainly needed" for x in r.reasons)


def test_francais_courant_is_hidden():
    r = score(ad("We are looking for a receptionist. Français courant exigé. No experience needed."), set())
    assert r.bucket == "hidden"


def test_years_of_experience_is_hidden():
    r = score(ad("We are looking for a waiter with at least 2 years of experience. English speaking."), set())
    assert r.bucket == "hidden"


def test_experience_is_a_plus_is_ok():
    r = score(ad("We are looking for a room attendant. Experience is a plus. English speaking team.",
                 title="Room attendant"), set())
    assert r.bucket == "good"


def test_years_preferred_counts_as_bonus():
    r = score(ad("We are looking for staff. 2 years of experience preferred. English speaking team.",
                 title="Hotel staff"), set())
    assert r.bucket == "good"


def test_years_required_with_beginners_welcome_is_hidden():
    # matcher v2: a hard requirement always wins over softening elsewhere in the ad
    r = score(ad("We are looking for staff. At least 2 years of experience. Beginners welcome. English speaking."), set())
    assert r.bucket == "hidden"


def test_good_german_advantage_is_not_a_problem():
    r = score(ad("We are looking for a dishwasher. Good German skills are an advantage. No experience needed."), set())
    assert r.bucket == "good"


def test_von_vorteil_before_phrase():
    r = score(ad("Wir suchen Sie. Von Vorteil sind gute Deutschkenntnisse. English is enough. Keine Erfahrung nötig."), set())
    assert r.bucket == "good"


def test_degree_required_is_hidden():
    r = score(ad("We are looking for an assistant. Bachelor's degree required. English speaking team."), set())
    assert r.bucket == "hidden"


def test_scam_flags():
    r = score(ad("Easy job from home! Contact us on WhatsApp. A small registration fee applies."), set())
    assert r.scam_flags
    assert r.bucket != "good"


def test_no_scam_flags_on_normal_ad():
    r = score(ad("We are looking for a kitchen helper. No experience needed. English speaking."), set())
    assert r.scam_flags == []


def test_driving_licence_skill():
    text = "We are looking for a delivery driver. Driving licence B required. No experience needed. English speaking."
    without = score(ad(text), set())
    with_skill = score(ad(text), {"driving_b"})
    assert without.bucket == "possible"
    assert with_skill.bucket == "good"


def test_unknown_language_info_is_low_confidence():
    r = score(ad("We are looking for a helper in our warehouse."), set())
    assert r.confidence == "low"
    assert r.bucket == "possible"


def test_advantage_after_comma_belongs_to_the_next_item():
    # Real Job-Room wording (2026-11-26): the "plus" is about English / other languages, not German.
    for text in ("Sie bringen sehr gute Deutschkenntnisse, Englisch von Vorteil, mit.",
                 "Gute Deutschkenntnisse, weitere Sprachen von Vorteil.",
                 "Très bonnes connaissances en allemand, autres langues un atout."):
        r = score(ad(text + " Keine Erfahrung nötig."), set())
        assert r.bucket == "hidden", text
        assert not any(x.effect == "ok" and x.group == "language" and "deutsch" in x.phrase.lower()
                       for x in r.reasons), text


def test_shared_advantage_in_one_clause_still_ok():
    r = score(ad("Gute Deutsch- und Englischkenntnisse sind von Vorteil. Keine Erfahrung nötig."), set())
    assert r.bucket != "hidden"
