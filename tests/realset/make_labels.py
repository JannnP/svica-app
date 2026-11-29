"""Write tests/realset/labels.json: my judgement of each ad for this user (read 2026-11-29).

Hidden ads were checked by their problem chips (every ad with 0-1 problems read in full, plus random samples of the
rest); ads that are reachable were read in full and given a tier."""
import json
import sys
from pathlib import Path

sys.path.insert(0, ".")
from modules.jobs.matcher import score  # noqa: E402
from tests.realset.load import LABELS, load_ads  # noqa: E402

READ = {  # id prefix: (label, why)
    # held-out batch (downloaded after the rules were tuned)
    "2140adcd": ("maybe", "Wood factory worker: experience a plus, German not mentioned"),
    "224447a1": ("out", "VTC taxi driver: professional licence, German"),
    "241a6f85": ("maybe", "Lidl store cleaner: experience a plus, onboarding given, German not mentioned"),
    "3c3ba82e": ("maybe", "Newspaper delivery"),
    "d6d06220": ("maybe", "Newspaper delivery"),
    "64754e24": ("likely", "Newspaper delivery, German A2 in the Job-Room field"),
    "6bba9086": ("likely", "Newspaper delivery, German A2 in the Job-Room field"),
    "bfe69b48": ("likely", "Newspaper delivery, German A2 in the Job-Room field"),
    "ba1f7f2a": ("maybe", "Construction worker: spoken German, level not stated"),
    "be94fa60": ("maybe", "Train cleaner: 2-3 years experience only a plus"),
    "ef48923d": ("long_shot", "Driver: German named, not entry-level"),
    "d578683e": ("out", "Coffee machine cleaner in Ticino: good Italian required"),
    "8639bf35": ("out", "Construction worker: experienced workers wanted, experience as mason required"),
    "12855a57": ("out", "Assembly worker: technical training such as Polymechaniker"),
    "1a04a41b": ("out", "Saturday cashier: students only, very good German"),
    "f54cd793": ("likely", "Kitchen helper, Bern: German A2 (Job-Room field), short ad"),
    "dc29a2d4": ("good", "Tea-room service, Bern: no experience needed, basic German"),
    "8d86eb91": ("good", "Sushi counter, Zurich: career changers welcome, German A2"),
    "c47aab92": ("good", "Wood factory worker: basic German, experience only a plus"),
    "855fc20f": ("likely", "Kitchen assistant, Valais: English or German is enough"),
    "e14c2ed6": ("likely", "ISS pool cleaning, St. Moritz: experience ideally, can make yourself understood in German"),
    "15bbf191": ("likely", "Fashion shop helper, Kreuzlingen: German and sales experience only a plus"),
    "f0dd8f43": ("maybe", "Burger delivery driver, Zug: German A2, English; needs a car licence"),
    "0c33fb30": ("maybe", "Newspaper delivery early morning: German never mentioned, needs bike or licence"),
    "264c8f77": ("maybe", "Newspaper delivery (same ad, other town)"),
    "4640216c": ("maybe", "Newspaper delivery (same ad, other town)"),
    "a5659cd3": ("maybe", "Newspaper delivery (same ad, other town)"),
    "cb11b638": ("maybe", "Newspaper delivery (same ad, other town)"),
    "dd4bd874": ("maybe", "Newspaper delivery (same ad, other town)"),
    "f4b97f93": ("maybe", "Newspaper delivery (same ad, other town)"),
    "1f19b123": ("maybe", "Cleaner 8 h/week, Glarus: asks for cleaning experience, German level unknown"),
    "49c247fe": ("maybe", "Kitchen helper, one-line ad: no requirements stated, ad in German"),
    "256935b6": ("maybe", "Internal delivery driver, Solothurn: ad in English, German a plus, needs licence B"),
    "128a6aea": ("long_shot", "Kita helper: working with children in German, training a plus"),
    "07538ee9": ("long_shot", "Snow clearing: wants people with their own vehicles or machines"),
    "55f4f456": ("long_shot", "Foundation construction worker: ad is only a stub, specialist work"),
    "7df2cc97": ("long_shot", "Factory worker: forklift licence, German not stated"),
    "94c8dae9": ("long_shot", "Factory worker: forklift licence, German not stated"),
    "dc2626ca": ("long_shot", "Driver, Italian one-line ad in Graubünden"),
    "1f99a875": ("out", "Nursing/Spitex role (stub ad): trained nurses"),
    "60ebe923": ("out", "Nursing role (stub ad)"),
    "b0bdbaab": ("out", "Nursing role (stub ad)"),
    "6baafbb6": ("out", "FaGe: needs the FaGe EFZ certificate"),
    "ba0a0f6b": ("out", "Bakery packing: German spoken and written well"),
    "a1b0c0ed": ("out", "Lab technician: EFZ/degree, years of experience, very good German"),
    "ea7271b0": ("out", "Car mechatronics technician: EFZ"),
    "9ca60fef": ("out", "Technical intern: must be a chemistry/materials student"),
    "df0676f1": ("out", "HR payroll internship: fluent German"),
    "6807e2dd": ("out", "Truck driving instructor: instructor licence, very good German"),
    "6fe45a8f": ("out", "Home help deputy team lead: trained, experienced, very good German"),
    "03ffe80d": ("out", "Truck driver C/E"),
    "046be773": ("out", "Forklift driver: licence and German"),
}


def main():
    out = {}
    unread = []
    for ad in load_ads():
        key = next((k for k in READ if ad.source_id.startswith(k)), None)
        if key:
            lab, why = READ[key]
            out[ad.source_id] = {"label": lab, "title": ad.title[:80], "why": why, "read": True}
            continue
        r = score(ad, set())
        if r.bucket != "hidden":
            unread.append((ad.source_id, ad.title))
            continue
        why = "; ".join(x.phrase for x in r.reasons if x.effect == "problem")[:160]
        out[ad.source_id] = {"label": "out", "title": ad.title[:80], "why": why, "read": False}
    LABELS.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(len(out), "labels;", "not labelled (shown but not read):", unread)


main()
