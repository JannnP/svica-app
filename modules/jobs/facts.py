"""Facts about the job itself, read from the ad: housing, contract, workload, start, pay, residence, permit.

These are not about whether YOU can get the job (matcher.py) but about what the job IS, so they are read from the whole
text, "We offer" lines included. Each fact says where it came from: the site's own field ("field") or the wording ("text").
Everything is regex on purpose: it is predictable, testable on saved ads, and nothing leaves the PC.
Stored as JSON in listings.facts; the card shows them as chips.
"""
from __future__ import annotations

import re
from datetime import date

F = re.IGNORECASE

# --- housing ----------------------------------------------------------------------------------
HOUSING = re.compile(
    r"personal(unterkunft|zimmer|haus|wohnung|wohnheim)|mitarbeiter(unterkunft|zimmer|wohnung|haus)|kost (und|&) logis|"
    r"\blogis\b|unterkunft|wohnm(ö|oe)glichkeit|wohnen (im|vor ort)|zimmer (im haus|vorhanden|zur verf(ü|ue)gung)|"
    r"wohnung (im haus|vorhanden|zur verf(ü|ue)gung)|"
    r"logement|log(é|e)e?s?\b.{0,12}\bnourri|chambre (à|a) disposition|chambre du personnel|h(é|e)bergement|"
    r"staff (accommodation|housing|room|house|apartment|lodging|quarters)|accommodation|live[- ]in|"
    r"(free|subsidi[sz]ed|shared) (housing|room)|housing (is )?(provided|included|available|offered)|"
    r"alloggio|vitto e alloggio", F)
HOUSING_NONE = re.compile(
    r"(keine|ohne|nicht) (unterkunft|wohnm(ö|oe)glichkeit|personalunterkunft|kost)|unterkunft[:\s]+(ist )?(leider )?nicht|"
    r"no (staff )?(accommodation|housing)|accommodation (is )?not|pas de logement|sans logement|"
    r"(selbst|eigenst(ä|ae)ndig|selber) (um|f(ü|ue)r) (eine )?(unterkunft|wohnung|wohnraum)|"
    r"(unterkunft|wohnung|wohnraum)[^.\n]{0,25}(selbst|eigenst(ä|ae)ndig|selber) (organisieren|suchen|finden|besorgen)", F)
HOUSING_ONLY_LOOKING = re.compile(r"(wohnung|unterkunft|zimmer|apartment|wohnraum)\s*(suche|gesucht)|auf der suche nach|"
                                  r"(suchen|suchst|suche|looking for|cherchez|cherches) (sie |du )?(eine |ein |a |un |une )?(unterkunft|wohnung|zimmer|logement|accommodation)", F)
HOUSING_MAYBE = re.compile(r"m(ö|oe)glich|auf (anfrage|wunsch|nachfrage)|bei bedarf|on request|if needed|upon request|"
                           r"sur demande|possible|available (on|upon)|vermittel|help (you )?(find|with)|hilfe bei der", F)
HOUSING_PAID = re.compile(r"gegen (entgelt|miete|geb(ü|ue)hr|bezahlung)|kostenpflichtig|(vom|im) lohn|lohnabzug|"
                          r"abzug|d(é|e)duit|à charge|for (a )?(fee|rent)|deduct|against payment|zu g(ü|ue)nstigen|"
                          r"verg(ü|ue)nstigt|subsidi[sz]ed|reduced", F)
# words that make a housing match meaningless (a cleaner of flats, a hotel's rooms, an accommodation sector)
HOUSING_NOISE = re.compile(r"(reinigung|reinigen|putzen|nettoyage|cleaning|vermietung|verwaltung) (von |der |de |of )?"
                           r"(unterk(ü|ue)nften|wohnungen|zimmern|logements|accommodation)|unterkunftsbetrieb|"
                           r"unterk(ü|ue)nfte (reinigen|putzen)", F)

# --- contract ----------------------------------------------------------------------------------
SEASONAL = re.compile(r"saison|season(al)?\b|\bwinter ?season|\bsummer ?season", F)
ON_CALL = re.compile(r"auf abruf|sur appel|on[- ]call|stundenlohn|stundenl(ö|oe)hner|im stundenlohn|hourly|"
                     r"temps partiel sur appel|einsatz(planung)? nach bedarf", F)
TEMPORARY = re.compile(r"(?<!un)befristet|tempor(ä|a)r|\btemporaire\b|\btemporary\b|\bcdd\b|int(é|e)rim|"
                       r"zeitlich begrenzt|projekteinsatz|einsatzdauer|mission (temporaire|de)|\bfixed[- ]term\b|"
                       r"vertretung|stellvertretung|remplacement", F)
PERMANENT = re.compile(r"unbefristet|festanstellung|feste anstellung|dauerstelle|\bcdi\b|\bpermanent\b|"
                       r"unbegrenzt|\bopen[- ]ended\b|anstellung auf unbestimmte|contrat à durée indéterminée", F)

# --- start --------------------------------------------------------------------------------------
START_NOW = re.compile(r"\b(ab|per) sofort|\bsofort\b|immediate(ly)?( start)?|d(è|e)s que possible|de suite|\basap\b|"
                       r"as soon as possible|nach vereinbarung|sofort verf(ü|ue)gbar|d(è|e)s maintenant|immediat", F)
MONTHS = {"januar": 1, "january": 1, "janvier": 1, "jan": 1, "februar": 2, "february": 2, "février": 2, "fevrier": 2,
          "märz": 3, "maerz": 3, "march": 3, "mars": 3, "april": 4, "avril": 4, "mai": 5, "may": 5, "juni": 6,
          "june": 6, "juin": 6, "juli": 7, "july": 7, "juillet": 7, "august": 8, "août": 8, "aout": 8,
          "september": 9, "septembre": 9, "oktober": 10, "october": 10, "octobre": 10, "november": 11, "novembre": 11,
          "dezember": 12, "december": 12, "décembre": 12, "decembre": 12}
_MONTH_RE = "|".join(sorted(MONTHS, key=len, reverse=True))
START_CTX = r"(?:ab|per|from|starting|start(?: date)?|beginn|eintritt|eintrittsdatum|d(?:è|e)s le|à partir du|a partir du|dès|ab dem|per dem)"
START_DMY = re.compile(START_CTX + r"[:\s]+(?:dem |the )?(\d{1,2})\.\s?(\d{1,2})\.(?:\s?(\d{4}|\d{2}))?", F)
START_DMONTH = re.compile(START_CTX + r"[:\s]+(?:dem |the )?(?:(\d{1,2})\.?\s?)?(" + _MONTH_RE + r")\b\.?\s?(\d{4})?", F)

# --- workload ------------------------------------------------------------------------------------
WORKLOAD_RANGE = re.compile(r"\b(\d{2,3})\s?(?:%\s?)?(?:-|–|bis|à|to)\s?(\d{2,3})\s?%", F)
WORKLOAD_ONE = re.compile(r"\b(\d{2,3})\s?%", F)
WORKLOAD_CTX = re.compile(r"pensum|besch(ä|ae)ftigungsgrad|taux d.activit|workload|arbeitszeit|temps de travail|stellenprozent|"
                          r"working time|penso", F)
FULL_TIME = re.compile(r"vollzeit|temps plein|full[- ]?time|100 ?%", F)
PART_TIME = re.compile(r"teilzeit|temps partiel|part[- ]?time", F)

# --- who can apply -------------------------------------------------------------------------------
RESIDENCE = re.compile(r"(wohnsitz|domizil|wohnort)\s+(in der|in) (der )?schweiz|wohnhaft in der schweiz|schweiz wohnhaft|"
                       r"ch[- ]wohnsitz|domicile en suisse|r(é|e)sidence en suisse|r(é|e)sidant en suisse|"
                       r"resid(e|ent|ing) in switzerland|swiss residen(ce|t)|living in switzerland|"
                       r"wohnsitz in der n(ä|ae)he|wohnsitz in der region", F)
RESIDENCE_LOCAL = re.compile(r"wohnsitz (im|in) (kanton|der region|umkreis|n(ä|ae)he|raum)|im umkreis von \d+ ?km", F)
SWISS_ONLY = re.compile(r"nur (f(ü|ue)r )?schweizer|(schweizer|ch)[- ]?(b(ü|ue)rger|staatsb(ü|ue)rger|staatsangeh(ö|oe)rige)|"
                        r"schweizer (b(ü|ue)rgerrecht|staatsb(ü|ue)rgerschaft|staatsangeh(ö|oe)rigkeit|pass)\b|"
                        r"swiss (citizen|nationality|passport)|nationalit(é|e) suisse|citoyen(neté)? suisse", F)
PERMIT = re.compile(r"ausweis (b|c|l)\b|permis (b|c|l)\b|niederlassungsbewilligung|aufenthaltsbewilligung|"
                    r"arbeitsbewilligung|arbeitserlaubnis|work (permit|authori[sz]ation)|permis de travail|"
                    r"bewilligung (b|c|l)\b|g(ü|ue)ltige[rn]? (bewilligung|ausweis)|valid (permit|work)|"
                    r"aufenthaltstitel", F)
EU_OK = re.compile(r"eu[/-]?efta|eu[- ]b(ü|ue)rger|eu citizen|citoyen[^.\n]{0,15}\bue\b|freiz(ü|ue)gigkeit", F)

# --- pay -------------------------------------------------------------------------------------------
MONEY = re.compile(r"(?:chf|sfr\.?|fr\.?)\s?(\d{1,3}(?:['’ .]\d{3})+|\d{2,6})(?:[.,](\d{1,2}))?(?!\d)"
                   r"(?:\s?(?:-|–|bis|à|to)\s?(?:(?:chf|sfr\.?|fr\.?)\s?)?(\d{1,3}(?:['’ .]\d{3})+|\d{2,6})(?:[.,](\d{1,2}))?(?!\d))?"
                   r"|(\d{1,3}(?:['’ .]\d{3})+|\d{2,6})(?:[.,](\d{1,2}))?\s?(?:chf|sfr\.?|francs?)\b", F)
MONEY_IGNORE = re.compile(r"geb(ü|ue)hr|\bfees?\b|frais|pr(ä|a)mie|bonus|spesen|rabatt|discount|kaution|deposit|miete|"
                          r"rent|umsatz|budget|kapital|gewinn|preis|prix|price|abzug|versicherung", F)
HOUR = re.compile(r"stunde|std\b|/ ?h\b|per hour|pro stunde|heure|hourly|stundenlohn|\bh\b", F)
MONTH = re.compile(r"monat|month|mois|monatslohn|/ ?mt|\bmt\b", F)
YEAR = re.compile(r"jahr|year|annual|\ban\b|annuel|13\.? ?monats", F)

CONTRACT_ORDER = ("seasonal", "on_call", "temporary", "permanent")


def _num(s: str, dec: str | None = None) -> float:
    n = float(re.sub(r"['’ .]", "", s)) if s else 0.0
    return n + (float("0." + dec) if dec else 0.0)


def _lines(text: str) -> list[str]:
    return [l.strip() for l in re.split(r"[\n\r]+|(?<=[.!?])\s+(?=[A-ZÄÖÜÀ-Ý])", text or "") if l.strip()]


def _housing(lines: list[str]) -> dict | None:
    best = None
    for line in lines:
        if HOUSING_NOISE.search(line) or HOUSING_ONLY_LOOKING.search(line):
            continue
        if HOUSING_NONE.search(line):
            return {"value": "none", "text": line[:120]}
        m = HOUSING.search(line)
        if not m:
            continue
        if m.group(0).lower() == "accommodation" and re.search(r"hotel|hospitality|industry|sector", line, F) and \
                not re.search(r"provide|offer|includ|free|staff", line, F):
            continue  # "accommodation industry"
        if HOUSING_PAID.search(line):
            value = "paid"
        elif HOUSING_MAYBE.search(line):
            value = "possible"
        else:
            value = "offered"
        rank = {"offered": 0, "paid": 1, "possible": 2}[value]
        if best is None or rank < best[0]:
            best = (rank, {"value": value, "text": line[:120]})
    return best[1] if best else None


def _start(text: str, today: date) -> dict | None:
    m = START_DMY.search(text)
    if m:
        d, mo, y = int(m[1]), int(m[2]), m[3]
        if 1 <= d <= 31 and 1 <= mo <= 12:
            year = (int(y) + 2000 if y and len(y) == 2 else int(y)) if y else None
            if year is None:
                year = today.year if (mo, d) >= (today.month, today.day) else today.year + 1
            try:
                return {"value": date(year, mo, d).isoformat()}
            except ValueError:
                pass
    m = START_DMONTH.search(text)
    if m:
        mo = MONTHS[m[2].lower()]
        year = int(m[3]) if m[3] else (today.year if mo >= today.month else today.year + 1)
        return {"value": f"{year}-{mo:02d}-{int(m[1]):02d}" if m[1] and 1 <= int(m[1]) <= 31 else f"{year}-{mo:02d}"}
    if START_NOW.search(text):
        return {"value": "now"}
    return None


def _workload(text: str, hint: tuple[int | None, int | None] | None) -> dict | None:
    if hint and hint[0]:
        return {"min": hint[0], "max": hint[1] or hint[0], "source": "field"}
    for line in _lines(text):
        ctx = WORKLOAD_CTX.search(line) or FULL_TIME.search(line) or PART_TIME.search(line)
        m = WORKLOAD_RANGE.search(line)
        if m and ctx and 10 <= int(m[1]) <= int(m[2]) <= 100:
            return {"min": int(m[1]), "max": int(m[2]), "source": "text"}
        m = WORKLOAD_ONE.search(line)
        if m and WORKLOAD_CTX.search(line) and 10 <= int(m[1]) <= 100:
            return {"min": int(m[1]), "max": int(m[1]), "source": "text"}
    if FULL_TIME.search(text) and not PART_TIME.search(text):
        return {"min": 100, "max": 100, "source": "text"}
    return None


def _pay(lines: list[str]) -> dict | None:
    for line in lines:
        if MONEY_IGNORE.search(line):
            continue
        for m in MONEY.finditer(line):
            lo = _num(m[1] or m[5], m[2] or m[6])
            hi = _num(m[3], m[4]) if m[3] else lo
            after = line[m.end():m.end() + 30]
            before = line[max(0, m.start() - 30):m.start()]
            near = after + " " + before
            if HOUR.search(after) or HOUR.search(before):
                unit = "hour"
            elif MONTH.search(near):
                unit = "month"
            elif YEAR.search(near):
                unit = "year"
            elif lo < 60:
                unit = "hour"
            elif 2000 <= lo <= 15000:
                unit = "month"
            else:
                unit = "year" if lo >= 24000 else None
            ok = {"hour": (15, 70), "month": (2500, 15000), "year": (30000, 180000)}.get(unit)
            if ok and ok[0] <= lo <= ok[1] and lo <= hi <= ok[1] * 1.5:
                return {"min": lo, "max": hi, "unit": unit, "source": "text"}
    return None


def extract(title: str, text: str, hints: dict | None = None, today: date | None = None) -> dict:
    """The facts of one ad. `hints` are fields the site itself gave (Job-Room employment, JSON-LD): they win over wording."""
    hints = hints or {}
    today = today or date.today()
    text = text or ""
    lines = _lines(f"{title}\n{text}")
    facts: dict = {}

    h = _housing(lines)
    if h:
        facts["housing"] = h

    tags = []
    if SEASONAL.search(text) or SEASONAL.search(title):
        tags.append("seasonal")
    if ON_CALL.search(text):
        tags.append("on_call")
    if hints.get("short_employment") or TEMPORARY.search(text):
        tags.append("temporary")
    if hints.get("permanent") or PERMANENT.search(text):
        tags.append("permanent")
    if hints.get("employment_type"):  # JSON-LD employmentType
        et = hints["employment_type"].lower()
        for key, tag in (("temporary", "temporary"), ("seasonal", "seasonal"), ("per_diem", "on_call"),
                         ("full_time", None), ("part_time", None), ("contractor", "temporary")):
            if key in et and tag and tag not in tags:
                tags.append(tag)
    if "permanent" in tags and ({"seasonal", "temporary"} & set(tags)) and not hints.get("permanent"):
        tags.remove("permanent")  # "befristet ... später unbefristet" and the like: the limited wording wins
    tags = [t for t in CONTRACT_ORDER if t in tags]
    if tags:
        facts["contract"] = {"value": tags[0], "all": tags, "source": "field" if hints.get("permanent") is not None and
                             (hints.get("permanent") or hints.get("short_employment")) else "text"}

    wl = _workload(text, (hints.get("workload_min"), hints.get("workload_max")))
    if wl:
        facts["workload"] = wl
    if hints.get("start_date") or hints.get("immediately"):
        facts["start"] = {"value": "now" if hints.get("immediately") else str(hints["start_date"])[:10], "source": "field"}
    else:
        st = _start(text, today)
        if st:
            facts["start"] = st | {"source": "text"}

    if hints.get("salary"):
        facts["pay"] = hints["salary"] | {"source": "field"}
    else:
        pay = _pay(lines)
        if pay:
            facts["pay"] = pay

    if RESIDENCE_LOCAL.search(text):
        facts["residence"] = {"value": "local"}
    elif RESIDENCE.search(text):
        facts["residence"] = {"value": "switzerland"}
    if SWISS_ONLY.search(text):
        facts["swiss_only"] = True
    elif PERMIT.search(text):
        facts["permit"] = {"value": "eu_ok" if EU_OK.search(text) else "asked"}
    if hints.get("expires"):
        facts["expires"] = str(hints["expires"])[:10]
    return facts


# --- how the facts are shown ----------------------------------------------------------------------

CONTRACT_LABEL = {"seasonal": "Seasonal", "on_call": "Hourly / on call", "temporary": "Temporary", "permanent": "Permanent"}
HOUSING_LABEL = {"offered": "Housing offered", "paid": "Housing offered (paid)", "possible": "Housing possible",
                 "none": "No housing"}


def pay_label(p: dict) -> str:
    unit = {"hour": "/h", "month": "/month", "year": "/year"}[p["unit"]]
    fmt = (lambda v: f"{v:.2f}".removesuffix(".00")) if p["unit"] == "hour" else (lambda v: f"{int(v):,}".replace(",", "'"))
    rng = fmt(p["min"]) if p["min"] == p["max"] else f"{fmt(p['min'])}-{fmt(p['max'])}"
    return f"CHF {rng}{unit}"


def chips(facts: dict) -> list[dict]:
    """[{kind, label, tone}] for the card. tone: ok (in your favour), warn (read this), info."""
    out: list[dict] = []
    h = (facts.get("housing") or {}).get("value")
    if h:
        out.append({"kind": "housing", "label": HOUSING_LABEL[h], "tone": "none" if h == "none" else "ok" if h == "offered" else "info"})
    c = facts.get("contract")
    if c:
        out.append({"kind": "contract", "label": CONTRACT_LABEL[c["value"]], "tone": "info"})
    w = facts.get("workload")
    if w:
        out.append({"kind": "workload", "label": f"{w['min']}%" if w["min"] == w["max"] else f"{w['min']}-{w['max']}%", "tone": "info"})
    s = facts.get("start")
    if s:
        v = s["value"]
        out.append({"kind": "start", "label": "Start now" if v == "now" else f"Start {v}", "tone": "info"})
    if facts.get("pay"):
        out.append({"kind": "pay", "label": pay_label(facts["pay"]), "tone": "ok"})
    if facts.get("swiss_only"):
        out.append({"kind": "swiss_only", "label": "Swiss citizens only", "tone": "warn"})
    r = (facts.get("residence") or {}).get("value")
    if r:
        out.append({"kind": "residence", "label": "Must live in Switzerland" if r == "switzerland" else "Must live nearby", "tone": "warn"})
    p = (facts.get("permit") or {}).get("value")
    if p:
        out.append({"kind": "permit", "label": "Permit mentioned" if p == "asked" else "EU/EFTA welcome", "tone": "info"})
    return out


PAY_RANGES = {"hour": (15, 70), "month": (2500, 15000), "year": (30000, 180000)}
UNIT_WORDS = {"HOUR": "hour", "MONTH": "month", "YEAR": "year", "WEEK": None, "DAY": None}


def salary_from_jsonld(base: dict | None) -> dict | None:
    """schema.org baseSalary (MonetaryAmount with a QuantitativeValue) -> {"min", "max", "unit"}, or None if odd."""
    if not isinstance(base, dict):
        return None
    val = base.get("value") if isinstance(base.get("value"), dict) else base
    unit = UNIT_WORDS.get(str(val.get("unitText") or "").upper())
    try:
        lo = float(val.get("minValue", val.get("value")))
        hi = float(val.get("maxValue", lo))
    except (TypeError, ValueError):
        return None
    cur = str(base.get("currency") or val.get("currency") or "CHF").upper()
    lo_ok, hi_ok = PAY_RANGES.get(unit, (1, 0))
    if cur != "CHF" or not unit or not (lo_ok <= lo <= hi <= hi_ok * 1.5):
        return None
    return {"min": lo, "max": hi, "unit": unit}
