"""What a saved search asks for. Every search has its own filters; they decide which stored flats belong in its results
and what the search links to the housing sites are built from.

A filter that is left empty means "don't care". A flat whose ad does not say (beds, pets, ...) is kept and the card says
"not stated", because most ads leave things out; a flat is dropped only when the ad says it does not fit."""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field, fields
from datetime import date

from modules.jobs.regions import CANTONS, distance_km, town_by_name

KIND_CHOICES = [
    ("flat", "Flat"), ("studio", "Studio"), ("room", "Room"), ("shared", "Shared flat (WG)"), ("house", "House"),
    ("serviced", "Serviced / holiday apartment"), ("staff", "Staff housing"),
]
TRI = ("", "yes", "no")


@dataclass
class Filters:
    kinds: list[str] = field(default_factory=list)       # empty = all kinds
    people: int = 0                                       # how many will live there (0 = not set)
    rooms_min: float = 0
    rooms_max: float = 0
    beds_min: int = 0
    size_min: int = 0
    size_max: int = 0
    rent_max: int = 0                                     # CHF per month, the whole rent
    rent_max_pp: int = 0                                  # CHF per month for each person
    deposit_max_months: float = 0                         # skip a deposit above this many months of rent
    furnished: str = ""                                   # "" | "yes" | "no"
    utilities_incl: bool = False
    pets: str = ""                                        # "" | "yes" (must allow pets)
    parking: bool = False
    balcony: bool = False
    washer: bool = False
    lift: bool = False
    transit_max: int = 0                                  # minutes on foot to a station, when the ad says
    move_from: str = ""                                   # ISO date: free on or after
    move_to: str = ""                                     # ISO date: free on or before
    stay_months: int = 0                                  # you need it this long: skip a minimum rental longer than this
    town: str = ""                                        # place to search around
    radius_km: int = 0
    cantons: list[str] = field(default_factory=list)
    no_scam: bool = True                                  # drop flats with warning signs
    include_unknown: bool = True                          # keep flats where the ad does not say


def _i(v, default=0) -> int:
    m = re.sub(r"[^\d]", "", str(v or ""))
    return int(m) if m else default


def _f(v) -> float:
    try:
        return float(str(v or "").replace(",", "."))
    except ValueError:
        return 0


def _d(v: str) -> str:
    try:
        return date.fromisoformat((v or "").strip()).isoformat()
    except ValueError:
        return ""


def from_form(form) -> Filters:
    g = form.get
    kinds = [k for k in form.getlist("kinds") if k in dict(KIND_CHOICES)]
    return Filters(
        kinds=kinds, people=_i(g("people")), rooms_min=_f(g("rooms_min")), rooms_max=_f(g("rooms_max")),
        beds_min=_i(g("beds_min")), size_min=_i(g("size_min")), size_max=_i(g("size_max")),
        rent_max=_i(g("rent_max")), rent_max_pp=_i(g("rent_max_pp")), deposit_max_months=_f(g("deposit_max_months")),
        furnished=g("furnished") if g("furnished") in TRI else "", utilities_incl=bool(g("utilities_incl")),
        pets="yes" if g("pets") == "yes" else "", parking=bool(g("parking")), balcony=bool(g("balcony")),
        washer=bool(g("washer")), lift=bool(g("lift")), transit_max=_i(g("transit_max")),
        move_from=_d(g("move_from")), move_to=_d(g("move_to")), stay_months=_i(g("stay_months")),
        town=(g("town") or "").strip(), radius_km=_i(g("radius_km")),
        cantons=[c for c in form.getlist("cantons") if c in CANTONS],
        no_scam=bool(g("no_scam")), include_unknown=bool(g("include_unknown")),
    )


def from_dict(d: dict | None) -> Filters:
    known = {f.name for f in fields(Filters)}
    return Filters(**{k: v for k, v in (d or {}).items() if k in known})


def to_dict(f: Filters) -> dict:
    return asdict(f)


def capacity(apt: dict) -> int | None:
    """How many people it sleeps, as far as the ad tells: the beds, else a guess from the rooms (Swiss counting:
    a 2.5-room flat is two people). None when we cannot tell."""
    if apt.get("beds"):
        return apt["beds"]
    if apt.get("kind") in ("room", "staff"):
        return None
    rooms = apt.get("rooms")
    if rooms:
        return max(1, int(rooms - 0.5))
    return 1 if apt.get("kind") == "studio" else None


def matches(apt: dict, f: Filters, today: date | None = None) -> list[str]:
    """Why a flat does NOT fit this search (empty list = it fits)."""
    out: list[str] = []
    unk = f.include_unknown

    def need(value, ok: bool, why: str) -> None:
        if value is None:
            if not unk:
                out.append(f"{why} (not stated)")
        elif not ok:
            out.append(why)

    if f.kinds and apt.get("kind") not in f.kinds:
        out.append("Another type")
    rooms = apt.get("rooms")
    if f.rooms_min:
        need(rooms, (rooms or 0) >= f.rooms_min, f"Fewer than {f.rooms_min:g} rooms")
    if f.rooms_max:
        need(rooms, (rooms or 0) <= f.rooms_max, f"More than {f.rooms_max:g} rooms")
    if f.beds_min:
        need(apt.get("beds"), (apt.get("beds") or 0) >= f.beds_min, f"Fewer than {f.beds_min} beds")
    if f.people:
        cap = capacity(apt)
        need(cap, (cap or 0) >= f.people, f"Too small for {f.people} people")
    size = apt.get("size")
    if f.size_min:
        need(size, (size or 0) >= f.size_min, f"Under {f.size_min} m²")
    if f.size_max:
        need(size, (size or 0) <= f.size_max, f"Over {f.size_max} m²")
    rent = apt.get("rent")
    if f.rent_max:
        need(rent, (rent or 0) <= f.rent_max, f"Over CHF {f.rent_max}")
    if f.rent_max_pp and rent:
        n = max(1, f.people) if apt.get("kind") in ("flat", "studio", "house", "serviced") else 1
        if rent / n > f.rent_max_pp:
            out.append(f"Over CHF {f.rent_max_pp} each")
    dm = apt.get("deposit_months")
    if f.deposit_max_months and dm and dm > f.deposit_max_months:
        out.append(f"Deposit of {dm:g} months")
    if f.furnished == "yes":
        need(apt.get("furnished"), apt.get("furnished") is True, "Not furnished")
    elif f.furnished == "no":
        need(apt.get("furnished"), apt.get("furnished") is False, "Furnished")
    if f.utilities_incl:
        need(apt.get("utilities_incl"), apt.get("utilities_incl") is True, "Utilities extra")
    if f.pets == "yes":
        need(apt.get("pets"), apt.get("pets") is True, "No pets")
    for key, label in (("parking", "No parking"), ("balcony", "No balcony"), ("washer", "No washing machine"), ("lift", "No lift")):
        if getattr(f, key):
            need(apt.get(key), apt.get(key) is True, label)
    if f.transit_max:
        need(apt.get("transit_min"), (apt.get("transit_min") or 0) <= f.transit_max, f"Station over {f.transit_max} min away")
    avail = apt.get("available")
    if (f.move_from or f.move_to) and avail:
        day = (today or date.today()).isoformat() if avail == "now" else avail
        if f.move_from and day < f.move_from and avail != "now":
            out.append("Free before your move-in date")
        if f.move_to and day > f.move_to:
            out.append("Free after your latest move-in date")
    elif (f.move_from or f.move_to) and not unk:
        out.append("Move-in date (not stated)")
    if f.stay_months and apt.get("min_months") and apt["min_months"] > f.stay_months:
        out.append(f"Minimum rental {apt['min_months']} months")
    if f.cantons and apt.get("canton") and apt["canton"] not in f.cantons:
        out.append("Another canton")
    elif f.cantons and not apt.get("canton"):
        need(None, False, "Canton")
    if f.town and f.radius_km:
        t = town_by_name(f.town)
        if t:
            if apt.get("lat") is None:
                need(None, False, "Place")
            elif distance_km(t["lat"], t["lon"], apt["lat"], apt["lon"]) > f.radius_km:
                out.append(f"More than {f.radius_km} km from {t['name']}")
    if f.no_scam and apt.get("scam"):
        out.append("Warning signs in the ad")
    return out


def summary(f: Filters) -> str:
    """One line for the list of past searches."""
    kinds = dict(KIND_CHOICES)
    bits: list[str] = []
    if f.kinds:
        bits.append(" / ".join(kinds[k].split(" (")[0] for k in f.kinds if k in kinds))
    if f.town:
        bits.append(f"{f.town}" + (f" ±{f.radius_km} km" if f.radius_km else ""))
    elif f.cantons:
        bits.append(", ".join(f.cantons))
    if f.people:
        bits.append(f"{f.people} people")
    if f.rooms_min or f.rooms_max:
        bits.append(f"{f.rooms_min:g}–{f.rooms_max:g} rooms" if f.rooms_min and f.rooms_max else
                    (f"{f.rooms_min:g}+ rooms" if f.rooms_min else f"up to {f.rooms_max:g} rooms"))
    if f.beds_min:
        bits.append(f"{f.beds_min}+ beds")
    if f.rent_max:
        bits.append(f"≤ CHF {f.rent_max}")
    if f.rent_max_pp:
        bits.append(f"≤ CHF {f.rent_max_pp} each")
    if f.furnished == "yes":
        bits.append("furnished")
    if f.pets == "yes":
        bits.append("pets")
    if f.stay_months:
        bits.append(f"{f.stay_months} months")
    return " · ".join(bits) or "Everything"
