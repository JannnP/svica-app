"""How likely you are to get a job that has no hard requirement against you (Good match and Possible ads).

The matcher already decides what is out of reach (Hidden). For the rest it hands over what it found
(signals), and this file turns that into a score from 0 to 100 and a colour tier:

    good       Good match: entry-level proof and your languages are fine
    likely     Possible, green:  most signs point your way, one thing unknown
    maybe      Possible, amber:  a real chance, but German or the experience wanted is unclear
    long_shot  Possible, grey:   several unknowns; usually an ad in German for a job with customers
    (below LONG_SHOT_MIN the ad goes to Hidden as "Very unlikely", so Possible stays worth reading)

Every point added or taken off is kept as a short English note, shown on the ad.
The weights live in rules/likelihood.json so they can be tuned without touching code.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path

from modules.jobs.regions import CANTONS

RULES = Path(__file__).resolve().parent / "rules" / "likelihood.json"
TIERS = ("good", "likely", "maybe", "long_shot", "unlikely")
TIER_LABELS = {"good": "Good match", "likely": "Likely", "maybe": "Maybe", "long_shot": "Long shot",
               "unlikely": "Very unlikely"}


@dataclass
class Signals:
    """What the matcher found in one ad (only facts, no scoring)."""
    ad_lang: str = "en"
    canton: str | None = None
    entry_family: str | None = None      # job family of an entry-level title ("cleaning", ...)
    beginner: bool = False                # "no experience needed", "Quereinsteiger willkommen"...
    english_ok: bool = False              # "English is enough", "English-speaking team"...
    german_low: bool = False              # German asked at A1/A2 or "basic" only
    german_soft: bool = False             # "German is an advantage" (not required)
    german_unstated: bool = False         # German named in the requirements without a level
    english_mention: bool = False
    preview: bool = False
    soft_experience: int = 0              # "experience is an advantage" lines
    missing_skills: list[str] = field(default_factory=list)   # small skills asked for that you have not ticked
    thin: bool = False                    # the ad text is very short, so requirements may be missing
    scam: bool = False
    entry_isco: bool = False              # Job-Room listed the ad under an elementary-occupation group (9xx)
    soft_hits: list[str] = field(default_factory=list)  # requirements that would have hidden the ad but need not: experience, german, french, foreign_ad, whatsapp


@lru_cache(maxsize=None)
def load_weights() -> dict:
    raw = json.loads(RULES.read_text(encoding="utf-8"))
    flags = re.IGNORECASE
    return {
        **{k: v for k, v in raw.items() if not k.startswith("_") and not isinstance(v, (dict, list))},
        "tiers": raw["tiers"],
        "customer_facing": re.compile(raw["customer_facing_titles"], flags),
        "back_of_house": re.compile(raw["back_of_house_titles"], flags),
        "easy_hire": re.compile(raw["easy_hire_words"], flags),
    }


def rate(sig: Signals, title: str, text: str, bucket: str) -> tuple[int, str, list[tuple[int, str]]]:
    """(score 0-100, tier, [(points, note), ...]) for an ad that is not Hidden."""
    w = load_weights()
    notes: list[tuple[int, str]] = []

    def add(points: int, note: str) -> None:
        if points:
            notes.append((points, note))

    region = CANTONS.get(sig.canton or "", {}).get("lang")
    customer = bool(w["customer_facing"].search(title))
    back = bool(w["back_of_house"].search(title)) or sig.entry_family in w["tiers"]["back_of_house_families"]

    # --- languages -------------------------------------------------------------------
    if sig.ad_lang == "en" or sig.english_ok:
        add(w["english_ok"], "English is fine" if sig.english_ok else "Ad is written in English")
    if sig.german_low:
        add(w["german_low"], "Only basic German asked for")
    if sig.german_soft and not sig.german_low:
        add(w["german_soft"], "German is only a plus")
    if sig.ad_lang == "de" and not (sig.english_ok or sig.german_low or sig.german_soft or "german" in sig.soft_hits):
        if customer:
            add(w["german_unknown_customer"], "In German, job with customers: German probably needed")
        elif back:
            add(w["german_unknown_back"], "In German, but a job with little talking")
        else:
            add(w["german_unknown"], "In German, German level not stated")
    if sig.german_unstated and not sig.german_low:
        add(w["german_named_no_level"], "Asks for German without saying how much")
    if region in ("fr", "it") and not sig.english_ok and sig.ad_lang != "de":  # a German ad there: German workplace
        add(w["french_region"], f"In the {'French' if region == 'fr' else 'Italian'}-speaking part")
    elif region == "bi" and not sig.english_ok and sig.ad_lang != "de":
        add(w["bilingual_region"], "Bilingual area: French may be expected")

    # --- experience --------------------------------------------------------------------
    if sig.beginner:
        add(w["beginner"], "Says no experience needed")
    if sig.entry_family:
        add(w["entry_title"], "Entry-level job title")
    if not sig.beginner and not sig.entry_family:
        add(w["not_entry"], "Not clearly an entry-level job")
    if sig.soft_experience:
        add(max(w["soft_experience_cap"], w["soft_experience"] * sig.soft_experience),
            "Experience is a plus, so experienced people will apply too")

    SOFT_NOTES = {
        "experience_unclear": "Asks for some experience, but it is an entry-level job: worth a try",
        "german": "Asks for German beyond A2, but the job has little talking: worth a try",
        "french": "Mentions French in a German-speaking or bilingual area",
        "foreign_ad": "Ad is not in German or English, but the job has little talking",
        "whatsapp": "Applies by WhatsApp or Telegram: check the employer first",
    }
    for kind in dict.fromkeys(sig.soft_hits):
        add(w[f"soft_{kind}"], SOFT_NOTES[kind])

    # --- other ---------------------------------------------------------------------------
    for skill in sig.missing_skills:
        add(w["missing_skill"], f"Asks for {skill}")
    if w["easy_hire"].search(f"{title}\n{text}"):
        add(w["easy_hire_points"], "Temporary, seasonal or helper work: hiring is quicker")
    if sig.preview:
        add(w["preview"], "Only a preview was read")
    elif sig.thin:
        add(w["thin"], "Very short ad: details may be missing")
    if sig.scam:
        add(w["scam"], "Scam warning signs")

    score = max(0, min(100, w["base"] + sum(p for p, _ in notes)))
    t = w["tiers"]
    if bucket == "good":
        tier = "good"
    elif score >= t["likely"]:
        tier = "likely"
    elif score >= t["maybe"]:
        tier = "maybe"
    elif score >= t["long_shot"]:
        tier = "long_shot"
    else:
        tier = "unlikely"
    return score, tier, notes
