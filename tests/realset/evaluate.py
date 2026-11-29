"""Score the labelled real-ad test set and report how often the matcher agrees with the labels.

    .venv/Scripts/python -m tests.realset.evaluate

Labels (tests/realset/labels.json), judged by reading each ad for this user (English, German up to A2, no French,
no degree, no work experience):
    out        clearly out of reach: must be Hidden
    good       no requirement against the user and clearly entry-level: Good match or green Likely
    likely     no hard requirement, most signs point the user's way
    maybe      a real chance, but German or the experience wanted is unclear
    long_shot  allowed to show, but several things speak against it (may also be Hidden as Very unlikely)
"""
from __future__ import annotations

from collections import Counter

from modules.jobs.matcher import score
from tests.realset.load import load_ads, load_labels

RANK = {"good": 0, "likely": 1, "maybe": 2, "long_shot": 3, "unlikely": 4, "out": 5}


def got_label(result) -> str:
    return "out" if result.bucket == "hidden" and result.tier != "unlikely" else (result.tier or "out")


def agrees(label: str, result) -> bool:
    """Exact for 'out'; within one tier for the rest (Good/Likely are one step apart, so are Long shot/Very unlikely)."""
    got = got_label(result)
    if label == "out":
        return got in ("out", "unlikely")
    if got == "out":
        return False
    return abs(RANK[label] - RANK[got]) <= 1


def evaluate() -> dict:
    labels = load_labels()
    ads = [a for a in load_ads() if a.source_id in labels]
    stats = Counter()
    for ad in ads:
        lab = labels[ad.source_id]["label"]
        r = score(ad, set())
        got = got_label(r)
        stats["total"] += 1
        stats[f"label_{lab}"] += 1
        if lab == "out":
            stats["out_total"] += 1
            stats["out_shown"] += got not in ("out", "unlikely")   # dangerous: out of reach but shown
        else:
            stats["in_total"] += 1
            stats["in_hidden"] += got == "out" or (got == "unlikely" and lab != "long_shot")  # lost: reachable, hidden
            stats["in_tier_ok"] += agrees(lab, r)
        stats["agree"] += agrees(lab, r)
    return stats


def main() -> None:
    s = evaluate()
    print(f"labelled ads: {s['total']}  (out {s['out_total']}, reachable {s['in_total']})")
    print(f"agreement: {s['agree']}/{s['total']}")
    print(f"out of reach but shown as Good/Possible: {s['out_shown']}/{s['out_total']}")
    print(f"reachable but Hidden: {s['in_hidden']}/{s['in_total']}")
    print(f"reachable and within one tier of the label: {s['in_tier_ok']}/{s['in_total']}")


if __name__ == "__main__":
    main()
