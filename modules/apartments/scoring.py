"""Hide rules, score and tiers for flats and rooms. Rule-based and explainable: every point has a written reason.

Same shape as the Jobs scoring (hide what is ruled out, then a score that starts at 50, then tiers), but made for
housing, where the real problem is not finding ads but being picked by the landlord:

- It never says "chance of getting it". The score is how well the ad fits a newcomer; nobody can estimate the landlord.
- The Betreibungsauszug is asked in most ads, so it lowers the score but never hides an ad (hiding would empty the list).
- Distance is measured to a chosen target (a person's job town), so each person can look at the same list their own way.
- Two profiles: "season" (a few months, probably furnished or a room) and "long" (12 months or more).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date

from modules.jobs.regions import distance_km

PROFILES = ("season", "long")
HIDE_KM = 40          # farther than this from the chosen target: hidden
MAX_DEPOSIT_MONTHS = 3  # Swiss law: a deposit may not be more than three months' rent
TIERS = (("likely", 65), ("maybe", 45), ("long_shot", 30))   # below 30: hidden; "good" = likely with nothing unknown


@dataclass
class Reason:
    effect: str      # "ok" | "problem" | "cap"
    text: str
    points: int = 0
    group: str = ""   # "distance" reasons are shown last on the card (the distance line already shows them)


@dataclass
class Settings:
    profile: str = "season"
    max_rent: int = 0           # CHF per person per month, 0 = no limit
    income: int = 0             # expected gross CHF per month per person, 0 = not given
    people: int = 1             # how many share a whole flat
    start: str = ""             # first day of the job, ISO date, "" = not set


@dataclass
class Result:
    bucket: str = "possible"    # "good" | "possible" | "hidden"
    tier: str = ""              # "good" | "likely" | "maybe" | "long_shot" | "" (hidden)
    score: int = 0
    reasons: list[Reason] = field(default_factory=list)
    unknown: list[str] = field(default_factory=list)
    distances: list[tuple[str, float]] = field(default_factory=list)   # (target label, km), nearest first
    per_person: int | None = None
    scam: list[str] = field(default_factory=list)


def per_person_rent(rent: int | None, kind: str, people: int) -> int | None:
    if not rent:
        return None
    return round(rent / people) if kind in ("flat", "studio") and people > 1 else rent


def _days_between(a: str, b: str) -> int | None:
    try:
        return (date.fromisoformat(a) - date.fromisoformat(b)).days
    except ValueError:
        return None


def assess(apt: dict, s: Settings, targets: list[dict], today: date | None = None) -> Result:
    """apt: a stored apartment row (facts as columns). targets: [{"label", "lat", "lon"}], already narrowed to the
    chosen one(s). Returns the bucket, tier, score and the reasons shown on the card."""
    today = today or date.today()
    r = Result()
    flags = set(apt.get("flags") or [])
    kind = apt.get("kind") or "flat"
    rent = apt.get("rent")
    score = 50
    hide: list[str] = []

    def add(effect: str, text: str, pts: int, group: str = "") -> None:
        nonlocal score
        score += pts
        r.reasons.append(Reason(effect, text, pts, group))

    # ---- Hide: the ad itself rules you out (or is not a home) ----
    if kind == "other":
        hide.append("Not a home to rent (parking, office or for sale)")
    if "swiss_only" in flags:
        hide.append("Swiss citizens only")
    if "needs_c" in flags:
        hide.append("Asks for a permit C (settled)")
    if "reserved" in flags:
        hide.append("Already rented")
    if apt.get("min_months") and apt["min_months"] >= 24:
        hide.append(f"Minimum rental {apt['min_months']} months")
    pp = per_person_rent(rent, kind, max(1, s.people))
    r.per_person = pp
    if s.max_rent and pp and pp > s.max_rent:
        hide.append(f"CHF {pp} each is over your limit of CHF {s.max_rent}")

    # ---- Distance to the chosen target(s) ----
    if targets:
        if apt.get("lat") is None or apt.get("lon") is None:
            r.unknown.append("place")
        else:
            ds = sorted(((t["label"], distance_km(apt["lat"], apt["lon"], t["lat"], t["lon"])) for t in targets
                         if t.get("lat") is not None), key=lambda x: x[1])
            r.distances = [(n, round(d)) for n, d in ds]
            if ds:
                d = ds[0][1]
                if d > HIDE_KM:
                    hide.append(f"{round(d)} km from {ds[0][0]}")
                elif d <= 10:
                    add("ok", f"{round(d)} km from {ds[0][0]}" if d >= 1 else f"In {ds[0][0]}", 12, "distance")
                elif d <= 25:
                    add("ok", f"{round(d)} km from {ds[0][0]}", 6, "distance")
                else:
                    add("problem", f"{round(d)} km from {ds[0][0]}", -15, "distance")
            else:
                r.unknown.append("place")

    # ---- Money ----
    if rent is None:
        r.unknown.append("rent")
    else:
        if s.income and pp:
            ratio = pp / s.income
            if ratio <= 0.30:
                add("ok", f"Rent is {round(ratio * 100)}% of your income", 5)
            elif ratio > 0.40:
                add("problem", f"Rent is {round(ratio * 100)}% of your income", -15)
        if apt.get("utilities_incl") is True:
            add("ok", "Utilities included", 5)
        elif apt.get("utilities_incl") is False:
            r.reasons.append(Reason("cap", "Utilities extra", 0))

    # ---- Profile: season (a few months) or long (a year or more) ----
    furnished, lease, mm = apt.get("furnished"), apt.get("lease") or "", apt.get("min_months")
    if s.profile == "season":
        if furnished is True:
            add("ok", "Furnished", 12)
        elif furnished is False and kind in ("flat", "studio"):
            add("problem", "Unfurnished", -10)
        if lease == "short":
            add("ok", "Short or flexible lease", 8)
        if mm and mm >= 12:
            add("problem", f"Minimum rental {mm} months", -15)
        if kind in ("room", "shared"):
            add("ok", "A room: cheaper and flexible", 4)
    else:
        if lease == "long":
            add("ok", "Open-ended lease", 10)
        elif lease == "short":
            add("problem", "Temporary lease", -10)
        if furnished is True:
            add("problem", "Furnished (usually dearer)", -5)
        if kind in ("flat", "studio") and (apt.get("rooms") or 0) >= 2:
            add("ok", "A whole flat", 5)

    # ---- Start date ----
    avail = apt.get("available")
    if s.start and avail:
        gap = 0 if avail == "now" else _days_between(avail, s.start)
        if gap is not None:
            if gap <= 14:
                add("ok", "Free when the job starts" if avail != "now" else "Free now", 5)
            elif gap > 30:
                add("problem", "Free more than a month after the job starts", -10)

    # ---- What the landlord asks for, and the language ----
    if "debt_extract" in flags:
        add("problem", "Asks for a Betreibungsauszug", -10)
    if "permit_b" in flags:
        r.reasons.append(Reason("cap", "Asks for permit B/L (you get it with a work contract)", 0))
    if "income_proof" in flags:
        r.reasons.append(Reason("cap", "Asks for proof of income", 0))
    if "english" in flags:
        add("ok", "English is fine", 5 if kind in ("room", "shared") else 3)
    if apt.get("text_len") is not None and apt["text_len"] < 200:
        add("problem", "Very short ad", -10)

    # ---- Warning signs ----
    scam = list(apt.get("scam") or [])
    dm = apt.get("deposit_months")
    if dm is None and apt.get("deposit_chf") and rent:
        dm = apt["deposit_chf"] / rent
    if dm and dm > MAX_DEPOSIT_MONTHS + 0.05:
        scam.append(f"Deposit of {dm:g} months (the legal maximum is {MAX_DEPOSIT_MONTHS})")
    floor = {"room": 250, "shared": 250, "studio": 500}.get(kind, 700)
    if rent and rent < floor and kind != "other":
        scam.append(f"CHF {rent} is far below normal Swiss rents")
    if scam:
        add("cap", f"{len(scam)} warning sign{'s' if len(scam) > 1 else ''}", -40)
    r.scam = scam

    # ---- Result ----
    r.score = max(0, min(100, score))
    if hide:
        r.bucket, r.tier = "hidden", ""
        r.reasons = [Reason("problem", h, 0) for h in hide] + [x for x in r.reasons if x.points <= 0 or x.effect == "cap"]
        return r
    if r.score < 30:
        r.bucket, r.tier = "hidden", ""
        return r
    for name, floor_ in TIERS:
        if r.score >= floor_:
            r.tier = name
            break
    r.bucket = "good" if (r.tier == "likely" and not r.unknown) else "possible"
    if r.bucket == "good":
        r.tier = "good"
    return r
