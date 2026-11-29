"""Print how the matcher sorts the test-set ads, to label them or to check a rule change.

    .venv/Scripts/python -m tests.realset.review            # every ad, one line each
    .venv/Scripts/python -m tests.realset.review --wrong    # only ads where the matcher disagrees with the label
    .venv/Scripts/python -m tests.realset.review --id 4e8636bd --full   # one ad with its chips and text
    options: --chips (show chips), --full (show text), --open (only Good/Possible or Hidden with <=1 problem)
"""
from __future__ import annotations

import sys

from modules.jobs.matcher import score
from tests.realset.evaluate import agrees
from tests.realset.load import load_ads, load_labels


def main(argv: list[str]) -> None:
    labels = load_labels()
    want_id = argv[argv.index("--id") + 1] if "--id" in argv else None
    for ad in load_ads():
        if want_id and not ad.source_id.startswith(want_id):
            continue
        r = score(ad, set())
        lab = labels.get(ad.source_id, {}).get("label", "?")
        problems = [x for x in r.reasons if x.effect == "problem"]
        if "--wrong" in argv and (lab == "?" or agrees(lab, r)):
            continue
        if "--open" in argv and r.bucket == "hidden" and len(problems) > 1:
            continue
        got = r.tier or r.bucket
        print(f"{ad.source_id[:8]} {got:9} {r.likelihood:3} label={lab:9} {r.ad_language} {ad.canton} | "
              f"{ad.title[:70]} || " + "; ".join(x.phrase[:60] for x in (problems or [x for x in r.reasons
                                                                                    if x.effect == 'cap']))[:200])
        if "--chips" in argv or want_id:
            for x in r.reasons:
                print(f"       {x.effect:7} {x.group:11} {x.phrase}")
            for n in r.notes:
                print(f"       note    {n}")
        if "--full" in argv:
            print("   " + ad.text[:5000].replace("\n", "\n   ") + "\n")


if __name__ == "__main__":
    main(sys.argv[1:])
