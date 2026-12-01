"""Reads the facts out of a flat, room or shared-flat ad (German, English, French): rent, rooms, size, furnished,
lease, deposit, what the landlord asks for, and warning signs. Rule-based, no AI. A fact that is not in the ad stays
None: the scoring then shows it as "not stated" instead of guessing."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import date

_NUM = r"\d{1,3}(?:[’'`’ .]\d{3})+|\d{3,5}"
_DEC = r"(?:[.,]\d{1,2}|[.,]-|\.-|\.–)?"
_MONEY = [
    re.compile(rf"(?:CHF|SFr\.?|Fr\.)\s*({_NUM}){_DEC}", re.I),
    re.compile(rf"({_NUM}){_DEC}\s*(?:CHF|SFr\.?|Fr\.|\.-|francs)", re.I),
]
RENT_MIN, RENT_MAX = 150, 15000
_NOT_RENT = re.compile(r"kaution|deposit|depot|garantie|nebenkosten|akonto|heiz|charges|utilities|parking|garage|"
                       r"einstellhalle|parkplatz|reinigung|cleaning|service|vermittl|commission|provision|fee|geb[üu]hr|"
                       r"kaufpreis|price of|verkaufspreis", re.I)
_RENT_LABEL = re.compile(r"miete|mietzins|rent|loyer|preis|price|prix|monthly|monat|mois|month", re.I)
_GROSS = re.compile(r"brutto|gross|charges comprises|charges incl|inkl\.? ?(?:nk|nebenkosten)|all[- ]?inclusive|"
                    r"warmmiete|utilities included|inkl\.? ?(?:heiz|neben)", re.I)
_NET = re.compile(r"netto|net rent|hors charges|excl\.? ?(?:utilities|charges)|exkl\.? ?(?:nk|nebenkosten)|"
                  r"zzgl\.? ?(?:nk|nebenkosten)|plus utilities|plus charges|kaltmiete|nebenkosten extra", re.I)

_ROOMS = [
    re.compile(r"(\d{1,2}(?:[.,][05])?)\s*[-‐\s]?\s*(?:zimmer|zi\b|zi\.|rooms?\b|pi[èe]ces?|locali|bedrooms?)", re.I),
    re.compile(r"(?:zimmer|rooms?|pi[èe]ces|anzahl zimmer|number of rooms)\s*[:：]?\s*(\d{1,2}(?:[.,][05])?)\b", re.I),
]
_SIZE = re.compile(r"(\d{2,3}(?:[.,]\d)?)\s*(?:m2|m²|m\s?2|qm|sqm|sq\.? ?m)\b", re.I)

_NOT_HOME_TITLE = re.compile(r"parkplatz|garage|einstellhalle|autoeinstellplatz|parking|stellplatz|b[üu]ro|bureau|office|"
                             r"gewerbe|commercial|laden\b|lager\b|storage|atelier|restaurant|praxis|depot|bastelraum", re.I)
_FOR_SALE = re.compile(r"kaufpreis|zu verkaufen|for sale|[àa] vendre|verkaufspreis|eigentumswohnung|purchase price", re.I)
_SHARED = re.compile(r"\bwg\b|wohngemeinschaft|shared (?:flat|apartment|house)|flatshare|colocation|\bcoloc\b|mitbewohner|"
                     r"flatmates?|roommates?", re.I)
_ROOM = re.compile(r"\bzimmer in\b|wg-?zimmer|room in\b|single room|private room|chambre (?:meubl|[àa] louer|dans)|"
                   r"m[öo]bliertes zimmer|untermiete(?:r)?\b|\bzimmer zu (?:vermieten|vergeben)|room for rent|"
                   r"room available", re.I)
_STUDIO = re.compile(r"studio|1[.,]?0?\s*[-\s]?zimmer|1-room", re.I)

_UNFURN = re.compile(r"unm[öo]bliert|nicht m[öo]bliert|unfurnished|non meubl|not furnished|ohne m[öo]bel", re.I)
_FURN = re.compile(r"m[öo]bli(?:e)?rt|furnished|meubl[ée]|voll eingerichtet|fully equipped room", re.I)
_UTIL_IN = re.compile(r"(?:nebenkosten|nk|charges|utilities)\s*(?:inkl|inklusive|included|comprises|comprises|enthalten)|"
                      r"inkl\.? ?(?:nebenkosten|nk|heizung)|all[- ]?inclusive|warmmiete|bruttomiete|"
                      r"incl(?:uding)? (?:all )?(?:utilities|charges)|utilities (?:are )?included", re.I)
_UTIL_OUT = re.compile(r"exkl\.? ?(?:nebenkosten|nk)|zzgl\.? ?(?:nebenkosten|nk)|plus (?:utilities|nebenkosten|charges)|"
                       r"hors charges|excl(?:uding)?\.? (?:utilities|charges)|kaltmiete|nettomiete", re.I)

_SHORT = re.compile(r"zwischenmiete|untermiete|sublet|sublease|sous-location|befristet|kurzfristig|short[- ]term|"
                    r"temporary|temporaire|limited (?:to|until)|limit[ée]e? [àa]|zeitlich begrenzt|"
                    r"nur f[üu]r \d+ monate|for \d+ months?|bis (?:ende )?(?:januar|februar|m[äa]rz|april|mai|juni|juli|"
                    r"august|september|oktober|november|dezember)|for the (?:winter|summer) season|saison", re.I)
_LONG = re.compile(r"unbefristet|permanent|long[- ]term|unlimited|ind[ée]termin[ée]e?|dur[ée]e ind[ée]termin", re.I)
_MIN_MONTHS = re.compile(r"(?:mindestmietdauer|mindestlaufzeit|mindestdauer|minimum (?:rental |rent |lease )?"
                         r"(?:period|term|duration)|dur[ée]e minimale|mindestens|at least)\D{0,25}?(\d{1,2})\s*"
                         r"(monat|monate|jahr|jahre|month|months|year|years|mois|ans?)\b", re.I)

_NOW = re.compile(r"per sofort|ab sofort|sofort verf[üu]gbar|available (?:now|immediately)|immediately|disponible (?:de suite|"
                  r"imm[ée]diatement|d[èe]s maintenant)|d[èe]s maintenant|nach vereinbarung|per sofort", re.I)
_DATE = re.compile(r"(?:ab|per|from|available(?: from)?|available on|d[èe]s le|disponible (?:le|d[èe]s le)|bezug(?:sbereit)?(?: ab)?)"
                   r"\s*[:\-]?\s*(\d{1,2})[./](\d{1,2})[./](\d{2,4})", re.I)
_DEPOSIT = re.compile(r"(?:mietkaution|kaution|deposit|garantie de loyer|garantie|depot|depotgarantie)\D{0,35}?"
                      r"(\d+(?:[.,]\d)?)\s*(?:monats?\s*mieten?|monatsmiete|months?(?:'? rent)?|mois|x\b|monate)", re.I)
_DEPOSIT_CHF = re.compile(rf"(?:mietkaution|kaution|deposit|garantie de loyer|depot)\D{{0,25}}?(?:CHF|Fr\.?)\s*({_NUM})", re.I)

# What the landlord asks for. "debt" = Betreibungsauszug: most Swiss landlords ask, so it lowers the score but never hides.
_FLAGS = {
    "debt_extract": re.compile(r"betreibungsauszug|betreibungsregister|auszug aus dem betreibungs|debt (?:enforcement|collection) "
                               r"(?:register|extract|excerpt|record)|excerpt from the debt|extrait (?:de l'office |du registre )?"
                               r"des poursuites|certificat de non[- ]poursuite|poursuites", re.I),
    "swiss_only": re.compile(r"nur schweizer|nur f[üu]r schweizer|schweizer b[üu]rger|swiss (?:citizens?|nationals?) only|"
                             r"only (?:for )?swiss|suisses? uniquement|keine ausl[äa]nder|no foreigners|nationalit[ée] suisse", re.I),
    "needs_c": re.compile(r"niederlassungsbewilligung|(?:ausweis|bewilligung|aufenthaltsbewilligung|permit|permis)\s*c\b|"
                          r"\bc[- ](?:bewilligung|permit|ausweis)\b|settled status", re.I),
    "permit_b": re.compile(r"(?:ausweis|bewilligung|aufenthaltsbewilligung|permit|permis)\s*[bl]\b|\b[bl][- ](?:bewilligung|permit)\b", re.I),
    "reserved": re.compile(r"\b(?:reserviert|bereits vermietet|schon vermietet|bereits vergeben|already rented|no longer available|"
                           r"d[ée]j[àa] lou[ée]|plus disponible)\b", re.I),
    "english": re.compile(r"\benglish\b|\bexpats?\b|englisch|anglais|international (?:students|people|flat)", re.I),
    "income_proof": re.compile(r"lohnabrechnung|lohnausweis|salary slip|payslip|proof of income|einkommensnachweis|fiches? de salaire|"
                               r"justificatif de revenu", re.I),
}
_SCAM = [
    ("Asks for Western Union, MoneyGram, gift cards or crypto",
     re.compile(r"western union|moneygram|gift ?cards?|geschenkkarte|bitcoin|crypto|paysafe|steam card", re.I)),
    ("Keys are sent by post or courier",
     re.compile(r"(?:schl[üu]ssel|keys?|cl[ée]s)\D{0,40}(?:post|courier|mail|dhl|ups|fedex|express|exp[ée]di)|"
                r"(?:by|via|per) (?:post|courier)|sent by courier", re.I)),
    ("Owner says they are abroad",
     re.compile(r"(?:im ausland|abroad|[àa] l'[ée]tranger|out of (?:the )?country|geschäftsreise|business trip|"
                r"currently (?:in|living in) (?!switzerland|zurich|geneva|bern|basel)[a-z]{4,}|on a mission|missionary)", re.I)),
    ("Asks for money before a viewing",
     re.compile(r"vorauszahlung|vorkasse|advance payment|pay(?:ment)? (?:first|before)|reservation fee|booking fee|"
                r"besichtigungsgeb[üu]hr|viewing fee|reservierungsgeb[üu]hr|acompte|deposit (?:first|to (?:reserve|secure)|"
                r"before (?:the )?viewing)|kaution (?:vorab|im voraus|vor (?:der )?besichtigung)", re.I)),
    ("No viewing possible",
     re.compile(r"keine besichtigung|no (?:physical )?viewing|viewing (?:is )?not possible|besichtigung nicht m[öo]glich|"
                r"virtual (?:tour|viewing) only|pas de visite", re.I)),
]

KINDS = ("flat", "room", "shared", "studio", "other")


@dataclass
class Facts:
    rent: int | None = None
    rent_kind: str = ""            # "net" | "gross" | "" (not stated)
    rooms: float | None = None
    size: int | None = None
    kind: str = "flat"             # flat | room | shared | studio | other (not a home)
    furnished: bool | None = None
    utilities_incl: bool | None = None
    lease: str = ""                # "short" | "long" | "" (not stated)
    min_months: int | None = None
    available: str | None = None   # "now" | "YYYY-MM-DD" | None
    deposit_months: float | None = None
    deposit_chf: int | None = None
    flags: list[str] = field(default_factory=list)        # debt_extract, swiss_only, needs_c, permit_b, reserved, english, income_proof
    scam: list[str] = field(default_factory=list)         # human-readable warning signs

    def asdict(self) -> dict:
        return dict(self.__dict__)


def _to_int(s: str) -> int:
    return int(re.sub(r"\D", "", s))


def _money_hits(text: str) -> list[tuple[int, int, int]]:
    """(position, amount, end) of every CHF amount in the text."""
    hits = []
    for rx in _MONEY:
        for m in rx.finditer(text):
            try:
                v = _to_int(m.group(1))
            except ValueError:
                continue
            hits.append((m.start(), v, m.end()))
    return sorted(set(hits))


def _rent(text: str) -> tuple[int | None, str]:
    best = None
    for pos, val, end in _money_hits(text):
        if not RENT_MIN <= val <= RENT_MAX:
            continue
        before = text[max(0, pos - 45):pos]
        after = text[end:end + 25]
        if _NOT_RENT.search(before[-25:]) and not _RENT_LABEL.search(before[-12:]):
            continue
        labelled = bool(_RENT_LABEL.search(before))
        rank = 0 if labelled else 1
        if best is None or rank < best[0]:
            best = (rank, val, before + " " + after)
        if rank == 0:
            break
    if not best:
        return None, ""
    ctx = best[2]
    kind = "gross" if _GROSS.search(ctx) else ("net" if _NET.search(ctx) else "")
    return best[1], kind


def _date(text: str) -> str | None:
    m = _DATE.search(text)
    if m:
        d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        y += 2000 if y < 100 else 0
        try:
            return date(y, mo, d).isoformat()
        except ValueError:
            return None
    return "now" if _NOW.search(text) else None


def extract(title: str, text: str) -> Facts:
    """Facts from an ad's title and full text. Missing facts stay None."""
    title, text = title or "", text or ""
    whole = f"{title}\n{text}"
    f = Facts()
    f.rent, f.rent_kind = _rent(whole)
    for rx in _ROOMS:
        m = rx.search(whole)
        if m:
            try:
                r = float(m.group(1).replace(",", "."))
            except ValueError:
                continue
            if 0.5 <= r <= 12:
                f.rooms = r
                break
    m = _SIZE.search(whole)
    if m:
        f.size = int(float(m.group(1).replace(",", ".")))

    if _NOT_HOME_TITLE.search(title) and not re.search(r"wohnung|apartment|flat|studio|zimmer|room|logement|appartement", title, re.I):
        f.kind = "other"
    elif _FOR_SALE.search(whole):
        f.kind = "other"
    elif _SHARED.search(title) or (_SHARED.search(whole) and _ROOM.search(whole)):
        f.kind = "shared"
    elif _ROOM.search(whole) and not f.rooms:
        f.kind = "room"
    elif _STUDIO.search(title) or (f.rooms == 1):
        f.kind = "studio"

    if _UNFURN.search(whole):
        f.furnished = False
    elif _FURN.search(whole):
        f.furnished = True
    if _UTIL_IN.search(whole):
        f.utilities_incl = True
    elif _UTIL_OUT.search(whole):
        f.utilities_incl = False

    if _SHORT.search(whole) and not _LONG.search(whole):
        f.lease = "short"
    elif _LONG.search(whole):
        f.lease = "long"
    m = _MIN_MONTHS.search(whole)
    if m:
        n = int(m.group(1))
        f.min_months = n * 12 if m.group(2).lower().startswith(("jahr", "year", "an")) else n
    f.available = _date(whole)

    m = _DEPOSIT.search(whole)
    if m:
        f.deposit_months = float(m.group(1).replace(",", "."))
    m = _DEPOSIT_CHF.search(whole)
    if m:
        f.deposit_chf = _to_int(m.group(1))

    for key, rx in _FLAGS.items():
        if rx.search(whole):
            f.flags.append(key)
    # a "permit B" mention inside an "or C" requirement is not a C-only ad
    if "needs_c" in f.flags and "permit_b" in f.flags:
        f.flags.remove("needs_c")
    for label, rx in _SCAM:
        if rx.search(whole):
            f.scam.append(label)
    return f
