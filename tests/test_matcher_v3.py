"""Fixes from the user's re-test (2026-11-28): 'si possible'-type softeners, duplicate chips, trade titles,
French ads and German ads without a stated level."""
from modules.jobs.matcher import score
from modules.jobs.models import Listing

SANITAIRE = ("Expérience dans le domaine du sanitaire et si possible avec un CFC ou expérience de plusieurs années")


def ad(text, title="Job", **kw):
    return Listing(source="proman", source_id="1", title=title, company="PROMAN", location="Neuchâtel",
                   canton="NE", text=text, url="http://x", **kw)


def chips(r, effect=None):
    return [(x.phrase, x.effect) for x in r.reasons if effect is None or x.effect == effect]


def test_si_possible_does_not_soften_required_experience():
    r = score(ad(f"Votre profil\n{SANITAIRE}\nEnglish speaking team.", title="Helper"), set())
    assert r.bucket == "hidden"
    assert (SANITAIRE[:80].rstrip() + "…", "problem") in chips(r) or (SANITAIRE, "problem") in chips(r)
    assert not any(e == "ok" and SANITAIRE[:40] in p for p, e in chips(r))


def test_si_possible_line_without_profile_heading_is_still_hard():
    # "ou expérience de plusieurs années" is a required alternative, not softened by "si possible"
    r = score(ad("Plusieurs années ? " + SANITAIRE + ". English speaking team.", title="Helper"), set())
    assert r.bucket == "hidden"


def test_installateur_sanitaire_is_hidden_and_chip_shown_once():
    r = score(ad(f"Nous recherchons un installateur sanitaire.\nVotre profil\n{SANITAIRE}", title="Installateur sanitaire (H/F)"), set())
    assert r.bucket == "hidden"
    phrases = [p for p, _ in chips(r)]
    assert len(phrases) == len(set(p.lower() for p in phrases))


def test_ideally_before_still_softens():
    r = score(ad("Your profile\nIdeally some experience in a kitchen\nNo experience needed\nEnglish speaking team",
                 title="Kitchen helper"), set())
    assert r.bucket == "good"


def test_if_possible_after_does_not_soften():
    for line in ("Experience in a hotel, if possible", "Erfahrung in der Gastronomie wenn möglich",
                 "Expérience en restauration si possible"):
        r = score(ad(f"Your profile\n{line}\nEnglish speaking team", title="Kitchen helper"), set())
        # "if possible" does not make it a plus: still asked for. For an entry-level job that is an unclear point
        # (Long shot with the reason shown), for a skilled one it stays hidden.
        assert r.bucket == "possible" and any(x.group == "experience" and x.effect == "cap" for x in r.reasons), line
        r = score(ad(f"Your profile\n{line}\nEnglish speaking team", title="Project manager"), set())
        assert r.bucket == "hidden", line


def test_duplicate_chips_are_merged():
    r = score(ad("Your profile\nExperience is a plus\nExperience is a plus\nEnglish speaking team", title="Kitchen helper"), set())
    keys = [(p.lower(), e) for p, e in chips(r)]
    assert len(keys) == len(set(keys))


def test_horlogerie_alone_is_not_entry_level():
    r = score(ad("Polishing watch cases. English speaking team.", title="Polisseur / Polisseuse - Horlogerie"), set())
    assert r.bucket == "hidden"  # polisseur is a skilled trade
    r2 = score(ad("Work in a watch factory. English speaking team.", title="Horlogerie - Genève"), set())
    assert not any(x.phrase.lower().startswith("entry-level job") for x in r2.reasons)
    r3 = score(ad("Assembly of watch parts. English speaking team.", title="Opératrice en horlogerie"), set())
    assert r3.bucket == "good"


def test_skilled_trades_are_hidden():
    for title in ("Installateur sanitaire (H/F)", "Électricien CFC", "Monteur électricien", "Peintre en bâtiment", "Menuisier",
                  "Charpentier", "Carreleur", "Ferblantier", "Chauffagiste", "Serrurier", "Soudeur", "Cuisinier", "Boulanger",
                  "Boucher", "Coiffeuse", "Sanitärinstallateur", "Elektroinstallateur EFZ", "Maler", "Schreiner", "Zimmermann",
                  "Plattenleger", "Spengler", "Heizungsinstallateur", "Schlosser", "Schweisser", "Bäcker", "Metzger", "Coiffeur"):
        r = score(ad("No experience needed. English speaking team.", title=title), set())
        assert r.bucket == "hidden", title


def test_helper_versions_of_trades_stay_entry_level():
    for title in ("Malerhelfer", "Aide-peintre", "Aide-cuisinier", "Zimmerfrau", "Zimmermädchen", "Aide-maçon"):
        r = score(ad("No experience needed. English speaking team.", title=title), set())
        assert r.bucket == "good", title


def test_french_ad_without_english_ok_is_hidden():
    r = score(ad("Nous cherchons une aide de cuisine pour notre restaurant. Débutant accepté. Vous aimez le travail en équipe.",
                 title="Aide de cuisine"), set())
    # a job with little talking (kitchen aide): French probably useful, but a Long shot rather than a wall
    assert r.bucket == "possible" and r.tier == "long_shot"
    assert ("Ad is in French: French probably useful, little talking in this job", "cap") in chips(r)
    # with customers it stays out of reach
    r = score(ad("Nous cherchons un serveur pour notre restaurant. Débutant accepté. Vous aimez le contact client.",
                 title="Serveur"), set())
    assert r.bucket == "hidden"
    assert ("Ad is in French: French almost certainly needed", "problem") in chips(r)


def test_french_ad_that_says_english_is_enough_is_not_hidden():
    r = score(ad("Nous cherchons une aide de cuisine pour notre restaurant. Débutant accepté. English is enough.",
                 title="Aide de cuisine"), set())
    assert r.bucket == "good"


def test_german_ad_without_level_is_possible():
    r = score(ad("Wir suchen eine Küchenhilfe für unser Restaurant. Quereinsteiger willkommen. Wir freuen uns auf dich.",
                 title="Küchenhilfe"), set())
    # "Quereinsteiger willkommen" in a job with little talking: a Good match even without a German level
    assert r.bucket == "good"
    r = score(ad("Wir suchen eine Servicemitarbeiterin für unser Restaurant. Quereinsteiger willkommen. Wir freuen uns auf dich.",
                 title="Servicemitarbeiterin"), set())
    assert r.bucket == "possible"
    assert ("Ad is in German: level not stated", "cap") in chips(r)


def test_very_short_german_ad_is_not_taken_for_english():
    # real Job-Room ad (2026-11-29): the whole description is one short German line
    r = score(ad("Rüsten ,Teller bereiten, Geschirr abwaschen", title="Küchenhilfe"), set())
    assert r.ad_language == "de"
    assert r.bucket == "possible"
