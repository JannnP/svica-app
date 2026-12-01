"""Scores a job ad against the user's rules (matcher v2).

The user can do: English, German up to A2, no French, no degree, no required experience.
- Any hard requirement (degree/apprenticeship, required experience, specialist tools or knowledge,
  German above A2, any French, a skilled job title) makes the ad Hidden. Softening elsewhere in
  the ad does not help; only softening in the SAME clause ("... is an advantage") does.
- Good needs positive proof: an entry-level job title or a "no experience needed"-type phrase,
  plus OK languages (ad in English, "English is enough", or German stated at A1/A2 only).
- Everything else is Possible.
Every decision keeps the exact words (or the requirement line) that caused it.
The word lists live in modules/jobs/rules/*.json.
"""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path

from modules.jobs import facts
from modules.jobs.likelihood import Signals, load_weights, rate
from modules.jobs.models import Listing, MatchResult, Reason
from modules.jobs.regions import CANTONS

RULES_DIR = Path(__file__).resolve().parent / "rules"
FLAGS = re.IGNORECASE
CEFR = re.compile(r"\b([ABC][12])\b", FLAGS)
LEVELS = ["A1", "A2", "B1", "B2", "C1", "C2"]
GERMAN_MAX = "A2"        # the user's limit
FRENCH_MAX = "A1"
CHIP_LEN = 80
IMPORTED_SOURCES = {"jobsch", "jobup", "hotelcareer", "indeed", "eures", "manual"}
PREVIEW_MARK = "[List preview]"
PREVIEW_MAX_CHARS = 300  # imported ads shorter than this are list-page previews
PREVIEW_PHRASE = "Preview only - open the ad and send it again for a full check"
JOBROOM_LANG = "[Job-Room language field]"
JOBROOM_EXP = "[Job-Room experience field]"

STOPWORDS = {
    "en": "the and you we are for with our your will to of is this in be as".split(),
    "de": "und der die das wir sie für mit unser unsere ist ein eine zu im den dem bei auf als oder ihr ihre jahre sind".split(),
    "fr": "et le la les nous vous pour avec une des est du au votre notre dans sur".split(),
    "it": "e il per con noi siamo una del della di che nel alla".split(),
}


@lru_cache(maxsize=None)
def load_rules() -> dict:
    def load(name):
        return json.loads((RULES_DIR / f"{name}.json").read_text(encoding="utf-8"))

    lang, req, titles, skills, scam = load("language"), load("requirements"), load("titles"), load("skills"), load("scam")
    one = lambda p: re.compile(p, FLAGS)
    comp = lambda pats: [one(p) for p in pats]
    alt = lambda pats: one("|".join(f"(?:{p})" for p in pats))
    heads = req["headings"]
    entry = titles["entry"]
    if isinstance(entry, list):
        entry = {"all": entry}
    return {
        # language
        "advantage": one(lang["advantage_words"]),
        "ideal": one(lang["ideal_words"]),
        "german": one(lang["german_words"]),
        "french": one(lang["french_words"]),
        "english": one(lang["english_words"]),
        "french_problem": one(lang["french_problem_words"]),
        "swiss_german": one(lang["swiss_german_words"]),
        "strength": one(r"\b(?:" + lang["strength_words"] + r")\b"),
        "required": one(r"\b(?:" + lang["required_words"] + r")\b"),
        "basic": one(r"\b(?:" + lang["basic_words"] + r")\b"),
        "negation": one(lang["negation_words"]),
        "negation_exc": one(lang.get("negation_exceptions", "(?!x)x")),
        "english_ok": comp(lang["english_ok"]),
        "english_mention": comp(lang["english_mention"]),
        "english_alt": one(lang.get("english_alternative", "(?!x)x")),
        # sections and requirements
        "head_req": alt(heads["requirements"]),
        "head_offer": alt(heads["offer"]),
        "head_other": alt(heads["other"]),
        "req_verbs": one(req["requirement_verbs"]),
        "self_desc": one(req["self_description"]),
        "self_exc": one(req["self_exceptions"]),
        "non_req_line": one(req.get("non_requirement_line", "(?!x)x")),
        "beginner": comp(req["beginner"]),
        "education": comp(req["education"]),
        "edu_negated": one(req.get("education_not_requirement", "(?!x)x")),
        "edu_skip": one(req.get("education_context_skip", "(?!x)x")),
        "exp_strong": comp(req["experience_strong"]),
        "exp_any": comp(req["experience_any"]),
        "exp_not_req": one(req["experience_not_requirement"]),
        "exp_not_req_after": one(req.get("experience_not_requirement_after", "(?!x)x")),
        "specialist": comp(req["specialist"]),
        "specialist_skip": one(req["specialist_skip_words"]),
        "tools": one(req["tools"]),
        # titles
        "skilled": comp(titles["skilled"]),
        "skilled_unless_beginner": comp(titles.get("skilled_unless_beginner", [])),
        "entry": {fam: comp(pats) for fam, pats in entry.items() if not fam.startswith("_")},
        # small skills and scams
        "skills": [(s["id"], s["label"], comp(s["patterns"]), bool(s.get("experience"))) for s in skills["skills"]],
        "scam": [(f["label"], comp(f["patterns"])) for f in scam["flags"] if not f.get("weak")],
        "scam_weak": [(f["label"], comp(f["patterns"])) for f in scam["flags"] if f.get("weak")],
    }


def skill_options() -> list[tuple[str, str]]:
    return [(sid, label) for sid, label, _, _ in load_rules()["skills"]]


def job_families() -> list[str]:
    return list(load_rules()["entry"])


MOJIBAKE = re.compile("[\u00c2\u00c3][\u0080-\u00bf]")


def _unmojibake(m: re.Match) -> str:
    try:
        return m.group(0).encode("latin-1").decode("utf-8")
    except UnicodeError:
        return m.group(0)


def normalise(text: str) -> str:
    # some boards send UTF-8 read as Latin-1: "jug\u00c3\u00a9e \u00c3\u00a9quivalente" -> "jug\u00e9e \u00e9quivalente"
    text = MOJIBAKE.sub(_unmojibake, text or "")
    return text.replace("\u2019", "'").replace("`", "'").replace("\u00a0", " ")


GENDER_MARKS = re.compile(r"[:*/_]in(nen)?\b|\((m|w|f|h|d)(\s*/\s*(m|w|f|h|d|x))+\)", FLAGS)


def detect_language(text: str) -> str:
    text = GENDER_MARKS.sub(" ", normalise(text))  # "Bauarbeiter:in" must not count as the English word "in"
    words = re.findall(r"[a-zàâäçéèêëîïôöùûüß']+", text.lower())
    counts = {lang: sum(1 for w in words if w in sw) for lang, sw in STOPWORDS.items()}
    best = max(counts, key=lambda k: counts[k])
    if counts[best] == 0:
        # very short ads ("Rüsten, Teller bereiten, Geschirr abwaschen") have no common words: go by the letters
        low = " ".join(words)
        if re.search(r"[äöüß]", low):
            return "de"
        if re.search(r"[éèêàçùœ]", low):
            return "fr"
        if len(words) < 12:
            return "unknown"  # "Autista addetto trasporti brevi persone": too little to tell, so not English
    return best if counts[best] > counts["en"] else "en"


# ---------------------------------------------------------------- text structure

BULLETS = re.compile(r"\s*[•·▪►✓✔■□◦●✨]\s*|\s+[-–]\s+(?=[A-ZÄÖÜÀ-Ý])|\s\?{1,4}\s(?=[A-ZÄÖÜÀ-Ý])")
SENTENCE = re.compile(r"(?<=[.!])\s+(?=[A-ZÄÖÜÀ-Ý\[])")  # not after "?": "Erfahrung? Kommt gut an." is one thought
CLAUSE = re.compile(r"(?<!-),|;|\s[-–]\s|\b(?:but|aber|mais|jedoch|however)\b", FLAGS)


POSSESSIVE = re.compile(r"^\W*(unsere?|our|nos|notre|vos|votre|ihre?|deine?|tes|ton)\s+(?=\w)", FLAGS)
MARKDOWN_BREAKS =re.compile(r"\s\*\s|#{2,}|-{3,}|={3,}")
LINE_BULLET = re.compile(r"^\s*([*•·▪►✓✔■□◦●+]|[-–]\s|\d+[.)]\s|[a-z][.)]\s)")
HEADLIKE_MAX = 60
# "ideally, you have ..." is one thought: the comma must not cut "ideally" off from what it softens
IDEAL_COMMA = re.compile(r"\b(ideally|idealerweise|idéalement|preferably|vorzugsweise|de préférence|optimalerweise)\s*,",
                         FLAGS)
# a requirement that stays hard even when the list it is in ends with "... is a plus"
HARD_MARKER = re.compile(r"\d+\s*\+?\s*(-\s*\d+\s*)?(years?|yrs|jahre?n?|ans?|années?|monate?n?|mois)\b|mehrjährig\w*|"
                         r"langjährig\w*|several years|plusieurs années|zwingend|required|mandatory|obligatoire|"
                         r"indispensable|exigée?s?|requise?s?|erforderlich|vorausgesetzt|unabdingbar|\bmust\b|\bmuss\b",
                         FLAGS)


def split_units_meta(text: str) -> list[tuple[str, bool]]:
    """Lines, bullets and sentences: the units a requirement is written in, each with 'looks like a heading'
    (a short line of its own, not a bullet, not ending like a sentence: "Das macht Sie erfolgreich")."""
    text = MARKDOWN_BREAKS.sub("\n", text)  # flattened Markdown: " * item", "### Heading ###", "-----"
    units = []
    for line in text.splitlines():
        bullet = bool(LINE_BULLET.match(line))
        parts = [s for part in BULLETS.split(line) for s in SENTENCE.split(part)]
        for sent in parts:
            sent = sent.strip(" \t*#-–:")
            if sent:
                headlike = (len(parts) == 1 and not bullet and len(sent) <= HEADLIKE_MAX and len(sent.split()) <= 8
                            and not re.search(r"[.,;!]$", sent))
                units.append((sent, headlike))
    return units


def split_units(text: str) -> list[str]:
    return [u for u, _ in split_units_meta(text)]


def split_clauses(unit: str) -> list[str]:
    return [c.strip() for c in CLAUSE.split(IDEAL_COMMA.sub(r"\1", unit)) if c and c.strip()]


def _heading(unit: str, rules) -> str | None:
    """'req' / 'offer' / 'other' if the unit is (or starts with) a section heading."""
    low = POSSESSIVE.sub("", unit.lower().strip())
    prefix = None
    if ":" in low[:80]:
        prefix = low.split(":", 1)[0]
    candidates = [prefix] if prefix is not None else []
    if len(low) <= 70:
        candidates.append(low)
    for cand in candidates:
        for key, name in (("head_offer", "offer"), ("head_req", "req"), ("head_other", "other")):
            m = rules[key].search(cand)
            # a heading must start the line (or be inside a short 'xxx:' lead-in)
            if m and (m.start() <= 3 or cand is prefix):
                return name
    # flattened ads: "Das bringst du mit Ausbildung als ..." (a heading of 2+ words that runs into the text).
    # Never for offer headings: skipping a long unit by mistake would hide requirements.
    for key, name in (("head_req", "req"), ("head_other", "other")):
        m = rules[key].match(low)
        if m and " " in m.group(0).strip() and (m.end() >= len(low) or not low[m.end()].isalnum()):
            return name
    return None


def _is_label(unit: str, rules) -> bool:
    """True if the unit is only a heading ('What we expect from you', 'Experience level'), with no content."""
    low = POSSESSIVE.sub("", unit.lower().strip(" :"))
    for key in ("head_offer", "head_req", "head_other"):
        m = rules[key].match(low)
        if m and len(low) - m.end() <= 15:
            return True
    return False


def _first(patterns, text: str):
    """First match of any pattern in text, or None."""
    for p in patterns:
        m = p.search(text)
        if m:
            return m
    return None


def _chip(unit: str) -> str:
    unit = re.sub(r"\s+", " ", unit).strip()
    return unit if len(unit) <= CHIP_LEN else unit[:CHIP_LEN].rstrip() + "…"


# Experience wording that stays a hard requirement even in an entry-level job: years, "several years", "proven", "required".
HARD_EXP = re.compile(r"\d+\s*\+?\s*(-\s*\d+\s*)?(years?|yrs|jahre?n?|ans?|années?|monate?n?|mois)\b|mehrjährig\w*|langjährig\w*|"
                      r"several years|plusieurs années|einschlägig\w*|fundiert\w*|solide|proven|track record|extensive|"
                      r"substantial|confirmée|avérée|significative|(erfahrung|experience|expérience) (ist |is |wird )?"
                      r"(erforderlich|required|mandatory|a must|essential|exigée|requise|zwingend|vorausgesetzt|unabdingbar)|"
                      r"(zwingend|unbedingt|must have|exigé)\w*|"
                      r"(suchen wir|we are looking for|nous recherchons|wir suchen)[^.]{0,40}\b(erfahrene\w*|experienced|"
                      r"expérimenté\w*|gelernte\w*|qualifizierte\w*)", FLAGS)
# German strength that stays a hard requirement even where little talking is needed
VERY_STRONG_DE = re.compile(r"kein problem|no problem|pas de probl|sprichst und schreibst|parles et écris|speak and write|"
                            r"(written|spoken) and (spoken|written)|flie(ss|ß)end|fluent|verhandlungssicher|muttersprach\w*|mother tongue|native|perfekt|perfect|excellent|"
                            r"ausgezeichnet|hervorragend|sehr gut|very good|\bc[12]\b|\bb2\b|business|wort und schrift|courant|"
                            r"couramment|ma[iî]trise|parfait", FLAGS)
# Job-Room occupation groups (CH-ISCO-3, 9xx = elementary work) -> job family, as entry-level evidence
ISCO_FAMILY = {"911": "cleaning", "921": "agriculture", "931": "construction", "932": "factory", "933": "warehouse",
               "941": "hospitality", "962": "general"}


ALTERNATIVE = re.compile(r"\b(ou|oder|or|sinon|otherwise)\b", FLAGS)


def _softened(clause: str, start: int, rules) -> bool:
    """'... is a plus' anywhere in the clause. 'ideally' / 'si possible' only for what follows it, and not past an
    'or': in "experience, si possible with a CFC or several years of experience" the years are a required alternative."""
    if rules["advantage"].search(clause):
        return True
    for m in rules["ideal"].finditer(clause):
        if m.start() < start and not ALTERNATIVE.search(clause, m.end(), start):
            return True
    return False


def _trailing_soft(clauses: list[str], rules) -> bool:
    """True if a list ends with '... is a plus' that belongs to the whole list:
    "Erfahrung in Wäschepflege, Bügeln und Kochen ist von Vorteil", "CFC de maçon, un atout".
    Not when the last item names a language of its own ("Gute Deutschkenntnisse, weitere Sprachen von Vorteil")."""
    if len(clauses) < 2:
        return False
    last = clauses[-1].rstrip(" .!)")
    ends = [m for m in rules["advantage"].finditer(last) if m.end() >= len(last) - 2]
    if not ends:
        return False
    if any(rules[k].search(last) for k in ("german", "french", "english")) or re.search(r"sprach|langue|language", last,
                                                                                         FLAGS):
        return False
    return not any(rules["required"].search(c) for c in clauses[:-1])


def _judge(group: str, matches, clause: str, chip: str, rules, add, soft_all: bool = False) -> None:
    """A clause is a hard requirement if ANY requirement found in it is not softened."""
    if not matches:
        return
    if soft_all or all(_softened(clause, m.start(), rules) for m in matches):
        add(group, clause, "ok")
    else:
        add(group, chip, "problem")


def _max_level(clause: str) -> str | None:
    levels = [m.group(1).upper() for m in CEFR.finditer(clause)]
    return max(levels, key=LEVELS.index) if levels else None


# ---------------------------------------------------------------- scoring

def is_preview(listing: Listing) -> bool:
    text = listing.text or ""
    return PREVIEW_MARK in text or (listing.source in IMPORTED_SOURCES and len(text.strip()) < PREVIEW_MAX_CHARS)


THIN_MAX_CHARS = 300   # an ad text shorter than this says too little to be sure of anything


def score(listing: Listing, skills: set[str], families: set[str] | None = None) -> MatchResult:
    """families: which job families count as entry-level proof (None = all)."""
    rules = load_rules()
    reasons: list[Reason] = []

    def add(group, phrase, effect):
        phrase = phrase.strip()
        if len(phrase) > 2 * CHIP_LEN:
            phrase = _chip(phrase)
        key = phrase.lower().rstrip(" .…")
        for i, r in enumerate(reasons):
            other = r.phrase.lower().rstrip(" .…")
            same_line = key.startswith(other) or other.startswith(key)  # a trimmed chip vs. the full clause
            if other == key or ({effect, r.effect} == {"ok", "problem"} and same_line):
                if r.effect != "problem" and effect == "problem":
                    reasons[i] = Reason(group, phrase, effect)
                return
        reasons.append(Reason(group, phrase, effect))

    title = normalise(listing.title)
    body = normalise(listing.text)
    full = f"{title}. {body}"
    ad_lang = listing.language or detect_language(full)
    sig = Signals(ad_lang=ad_lang, canton=listing.canton)

    # --- Walk the ad ----------------------------------------------------------------------
    beginner = False
    english_ok = False
    english_mention = False
    german_low = False
    german_soft: list[str] = []
    jobroom_exp: str | None = None
    units = split_units_meta(full)

    def next_section(unit: str, headlike: bool, section: str | None) -> tuple[str | None, str | None]:
        """(heading found in this unit, section after it). An offer list ends at the next heading-like line,
        even one the word lists do not know ("Kurzüberblick Position", "Das macht Sie erfolgreich")."""
        head = _heading(unit, rules)
        if head:
            return head, head
        if section == "offer" and headlike:
            return None, None
        return None, section

    # beginner / English-OK phrases count anywhere except in the offer section; find them first
    section = None
    for unit, headlike in units:
        if unit.startswith(JOBROOM_EXP):
            jobroom_exp = unit[len(JOBROOM_EXP):].strip(" .")
            continue
        _, section = next_section(unit, headlike, section)
        if section == "offer":
            continue
        for p in rules["beginner"]:
            m = p.search(unit)
            if m:
                beginner = True
                add("experience", m.group(0), "ok")
        for p in rules["english_ok"]:
            m = p.search(unit)
            if m:
                english_ok = True
                add("language", m.group(0), "ok")
        if rules["english_alt"].search(unit):
            english_ok = True
        for p in rules["english_mention"]:
            if p.search(unit):
                english_mention = True

    # --- Title --------------------------------------------------------------------------
    entry_title = False
    skilled = _first(rules["skilled"], title) or (None if beginner else _first(rules["skilled_unless_beginner"], title))
    if skilled:
        add("title", f"Skilled role: {skilled.group(0).strip()}", "problem")
    else:
        for fam, pats in rules["entry"].items():
            if families is not None and fam not in families:
                continue
            m = _first(pats, title)
            if m:
                entry_title = True
                sig.entry_family = fam
                add("title", f"Entry-level job: {m.group(0).strip()}", "ok")
                break

    isco = str((listing.extra or {}).get("isco") or "")
    if not skilled and not entry_title and ISCO_FAMILY.get(isco) and (families is None or ISCO_FAMILY[isco] in families):
        entry_title = True
        sig.entry_family = ISCO_FAMILY[isco]
        sig.entry_isco = True
        add("title", "Entry-level job: Job-Room lists it as elementary work", "ok")
    w = load_weights()
    customer = bool(w["customer_facing"].search(title))
    back = bool(w["back_of_house"].search(title)) or sig.entry_family in w["tiers"]["back_of_house_families"]
    entry_job = entry_title and not skilled
    little_talk = back and not customer          # cleaning, kitchen back office, warehouse: German matters less
    region = CANTONS.get(listing.canton or "", {}).get("lang")
    french_soft_ok = ad_lang == "de" or region in ("de", "bi")   # plain "French" in a German ad or area: not a must

    preview = is_preview(listing)
    if preview:
        add("preview", PREVIEW_PHRASE, "cap")
    thin = not preview and len(body.strip()) < THIN_MAX_CHARS

    section = None
    for unit, headlike in units:
        if unit.startswith(JOBROOM_EXP):
            continue
        forced = unit.startswith(JOBROOM_LANG)  # structured field: always a requirement, whatever the section
        if not forced:
            head, section = next_section(unit, headlike, section)
            if section == "offer":
                continue
            if head:
                # "Your profile" alone is a label, not a requirement; "Your profile: you have ..." keeps the rest
                if ":" in unit[:80]:
                    unit = unit.split(":", 1)[1].strip()
                elif _is_label(unit, rules):
                    continue
                if not unit:
                    continue
        verb_line = bool(rules["req_verbs"].search(unit))
        self_desc = bool(rules["self_desc"].search(unit)) and not rules["self_exc"].search(unit)
        req_ctx = forced or section == "req" or verb_line
        if (self_desc and section != "req") or (not forced and rules["non_req_line"].search(unit)):
            continue
        long_unit = len(unit) > 2 * CHIP_LEN
        clauses = split_clauses(unit)
        trailing_soft = _trailing_soft(clauses, rules)

        for i, clause in enumerate(clauses):
            if any(p.search(clause) for p in rules["beginner"]):
                continue  # "no experience needed" is never a requirement
            # in a long flattened paragraph show the clause itself, not the start of the paragraph
            chip = _chip(clause if long_unit else unit)
            soft_all = trailing_soft and i < len(clauses) - 1 and not HARD_MARKER.search(clause)

            # languages ----------------------------------------------------------------
            if rules["english_alt"].search(clause):
                english_ok = True
                add("language", clause, "ok")  # "Good English or German skills": English alone is enough
                continue
            g_low = _language_clause(clause, req_ctx, chip, rules, add, soft_all, german_soft,
                                     lenient_de=little_talk, fr_soft_ok=french_soft_ok, soft_hits=sig.soft_hits)
            german_low = german_low or g_low

            # small skills the user can tick ---------------------------------------------
            skill_hit = False
            for sid, label, pats, is_exp in rules["skills"]:
                m = _first(pats, clause)
                if not m:
                    continue
                skill_hit = True
                if sid in skills:
                    add("skill", f"{m.group(0).strip()} (you have this)", "ok")
                elif soft_all or _softened(clause, m.start(), rules):
                    add("skill", f"{m.group(0).strip()} (a plus, not a must)", "ok")
                    if is_exp:
                        sig.soft_experience += 1
                elif is_exp and req_ctx:
                    if entry_job and not HARD_EXP.search(clause):
                        add("experience", chip, "cap")
                        sig.soft_hits.append("experience_unclear")
                    else:
                        add("experience", chip, "problem")
                else:
                    add("skill", f"{m.group(0).strip()} (asks for: {label})", "cap")
                    if label not in sig.missing_skills:
                        sig.missing_skills.append(label)
            if skill_hit:
                continue

            # education ------------------------------------------------------------------
            edu = [] if rules["edu_skip"].search(clause) else \
                [m for p in rules["education"] for m in p.finditer(clause)
                 if not rules["edu_negated"].search(clause[:m.start()])]  # "Betreuerinnen ohne Fachausweis"
            _judge("education", edu, clause, chip, rules, add, soft_all)

            # experience -----------------------------------------------------------------
            exp = [m for p in rules["exp_strong"] for m in p.finditer(clause)]
            mentions = [m for p in rules["exp_any"] for m in p.finditer(clause)
                        if not (rules["exp_not_req"].search(clause[:m.start()])
                                or rules["exp_not_req_after"].search(clause[m.end():m.end() + 40]))]
            if req_ctx:
                exp += mentions
            elif not exp and mentions and all(_softened(clause, m.start(), rules) for m in mentions):
                exp = mentions  # outside requirement context a softened mention is still worth showing
            if exp and (soft_all or all(_softened(clause, m.start(), rules) for m in exp)):
                sig.soft_experience += 1
            if exp and entry_job and not HARD_EXP.search(clause) and \
                    not (soft_all or all(_softened(clause, m.start(), rules) for m in exp)):
                # some experience asked, but the job is entry-level: an unclear point, not a wall
                add("experience", chip, "cap")
                sig.soft_hits.append("experience_unclear")
            else:
                _judge("experience", exp, clause, chip, rules, add, soft_all)

            # specialist knowledge and professional tools (requirement context only) ------
            if req_ctx and not forced:
                hits = [] if rules["specialist_skip"].search(clause) else \
                    [m for p in rules["specialist"] for m in p.finditer(clause)]
                hits += list(rules["tools"].finditer(clause))
                _judge("skill", hits, clause, chip, rules, add, soft_all)

    # --- Job-Room structured experience field ------------------------------------------
    if jobroom_exp and not beginner:
        if entry_job and "1 year" in jobroom_exp and "3" not in jobroom_exp:
            add("experience", f"Job-Room: {jobroom_exp}", "cap")
            sig.soft_hits.append("experience_unclear")
        else:
            add("experience", f"Job-Room: {jobroom_exp}", "problem")

    # --- Scams ------------------------------------------------------------------------
    scam_flags = [label for label, pats in rules["scam"] if any(p.search(full) for p in pats)]
    if scam_flags:
        add("scam", "Scam warning signs: never a Good match", "cap")
    elif any(p.search(full) for _, pats in rules["scam_weak"] for p in pats):
        # WhatsApp alone is common with small hotels and cleaning firms: a note and a small penalty, not a scam
        sig.soft_hits.append("whatsapp")

    # --- Bucket -----------------------------------------------------------------------
    lang_ok = ad_lang == "en" or english_ok or german_low
    if ad_lang in ("fr", "it") and not english_ok:
        lang_ok = False  # "German A2" in an Italian ad does not mean Italian is not needed
    if not lang_ok:
        if ad_lang in ("fr", "it"):
            # The user speaks no French (or Italian): an ad written in it that never says English is enough needs it.
            name = {"fr": "French", "it": "Italian"}[ad_lang]
            if entry_job and little_talk and not any(r.effect == "problem" for r in reasons):
                add("ad_language", f"Ad is in {name}: {name} probably useful, little talking in this job", "cap")
                sig.soft_hits.append("foreign_ad")
            else:
                add("ad_language", f"Ad is in {name}: {name} almost certainly needed", "problem")
        elif ad_lang == "de" and not any(r.effect == "problem" for r in reasons):
            add("ad_language", "Ad is in German: level not stated" +
                (" (only mentions English skills)" if english_mention else ""), "cap")
    has_problem = any(r.effect == "problem" for r in reasons)
    entry = entry_title or beginner
    if not has_problem and not entry:
        add("experience", "Not clearly an entry-level job", "cap")

    # A German ad for a job with little talking that says outright "no experience needed" is a good match even
    # though it never names a German level: nobody asks for German at an interview for a dishwasher, and the
    # German-ad penalty in the score still applies.
    benign_german = ad_lang == "de" and little_talk and beginner and not german_soft
    caps = any(r.effect == "cap" and not (benign_german and r.group == "ad_language") for r in reasons)
    caps = caps or "whatsapp" in sig.soft_hits   # not a scam, but "check the employer first" is no Good match
    if has_problem:
        bucket, confidence = "hidden", "high"
    elif entry and (lang_ok or benign_german) and not caps:
        bucket = "good"
        confidence = "high" if beginner else "medium"
    else:
        bucket = "possible"
        evidence = any(r.effect in ("ok", "problem") for r in reasons)
        confidence = "medium" if evidence and not preview else "low"
    if preview:
        confidence = "low"

    # --- How likely (Good and Possible only) --------------------------------------------
    points, tier, notes = 0, "", []
    if bucket != "hidden":
        sig.beginner, sig.english_ok, sig.german_low = beginner, english_ok, german_low
        sig.english_mention, sig.preview, sig.thin, sig.scam = english_mention, preview, thin, bool(scam_flags)
        sig.german_soft = bool(german_soft)
        sig.german_unstated = any(r.phrase.startswith("German level not stated") for r in reasons)
        points, tier, notes = rate(sig, title, body, bucket)
        if bucket == "good" and tier != "good":
            bucket = "possible"  # e.g. a very short ad: nothing against it, but too little to be sure
        if tier == "unlikely":
            bucket, confidence = "hidden", "medium"
            worst = ", ".join([n.lower() for p, n in sorted(notes) if p < 0][:2])
            add("likelihood", f"Very unlikely: {worst}"[:CHIP_LEN + 20], "problem")
    ad_facts = facts.extract(listing.title, listing.text, {**listing.extra, "expires": listing.expires})
    return MatchResult(bucket=bucket, confidence=confidence, reasons=reasons, ad_language=ad_lang, scam_flags=scam_flags,
                       likelihood=points, tier=tier, notes=[n for _, n in notes], facts=ad_facts)


def _language_clause(clause: str, req_ctx: bool, chip: str, rules, add, soft_all: bool = False,
                     german_soft: list | None = None, lenient_de: bool = False, fr_soft_ok: bool = False,
                     soft_hits: list | None = None) -> bool:
    """Checks German/French/English wording in one clause. Returns True if German is stated at A1/A2.
    Clauses where German is only a plus are appended to german_soft."""
    german_soft = [] if german_soft is None else german_soft
    soft_hits = [] if soft_hits is None else soft_hits
    has_de = bool(rules["german"].search(clause))
    has_fr = bool(rules["french"].search(clause))
    fr_word = rules["french_problem"].search(clause)
    if not (has_de or has_fr or fr_word or rules["english"].search(clause)):
        return False
    level = _max_level(clause)
    lang_at = min([m.start() for k in ("german", "french") for m in [rules[k].search(clause)] if m] or [0])
    soft = soft_all or _softened(clause, lang_at, rules)
    negated = bool(rules["negation"].search(clause)) and not rules["negation_exc"].search(clause)
    strong = bool(rules["strength"].search(clause))
    required = bool(rules["required"].search(clause))
    basic = bool(rules["basic"].search(clause))
    german_low = False

    if has_de:
        if soft or negated:
            german_soft.append(clause)  # "German is an advantage": not required, but the ad still is in German
            add("language", clause, "ok")
        elif rules["swiss_german"].search(clause):
            add("language", chip, "problem")
        elif level:
            if LEVELS.index(level) <= LEVELS.index(GERMAN_MAX):
                german_low = True
                add("language", clause, "ok")
            elif lenient_de and level == "B1":   # B1 in a job with little talking: a long shot, not a wall
                add("language", chip, "cap")
                soft_hits.append("german")
            else:
                add("language", chip, "problem")
        elif basic:
            german_low = True
            add("language", clause, "ok")
        elif (strong or required) and lenient_de and not VERY_STRONG_DE.search(clause):
            add("language", chip, "cap")   # "gute Deutschkenntnisse" for a cleaner or dishwasher
            soft_hits.append("german")
        elif strong or required:
            add("language", chip, "problem")
        elif req_ctx:
            add("language", f"German level not stated: {clause}"[:CHIP_LEN], "cap")

    if has_fr or fr_word:
        if (soft or negated) and not fr_word:
            add("language", clause, "ok")
        elif fr_word:
            add("language", chip, "problem")
        elif level:
            if LEVELS.index(level) <= LEVELS.index(FRENCH_MAX):
                add("language", clause, "ok")
            else:
                add("language", chip, "problem")
        elif basic:
            add("language", clause, "ok")
        elif fr_soft_ok and not strong and not required:
            add("language", chip, "cap")   # plain "Französischkenntnisse" next to a German ad: not stated as a must
            soft_hits.append("french")
        elif strong or required or req_ctx:
            add("language", chip, "problem")
    return german_low
