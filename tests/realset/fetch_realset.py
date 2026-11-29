"""Download a fresh batch of real Job-Room ads (full detail JSON) for the labelled test set.

    .venv/Scripts/python -m tests.realset.fetch_realset [per_search] [max_total]

Ads already in raw/ are kept; only new ones are downloaded (1 request per second).
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

from modules.jobs.sources.jobroom import DETAIL, SEARCH, JobRoom

RAW = Path(__file__).resolve().parent / "raw"
CODES = ["513", "941", "911", "933", "932", "921", "523", "931", "962", "834", "832", "516", "515", "522", "532"]
KEYWORDS = ["English", "Englisch", "ohne Erfahrung", "Quereinsteiger", "sans expérience", "Aushilfe", "Saison",
            "Housekeeping", "Küchenhilfe", "Reinigung", "Lager", "Produktion", "Hilfsarbeiter", "Kommissionierer",
            "Erntehelfer", "Zimmermädchen", "Hotel", "Restaurant", "Verpackung", "Montage", "Mitarbeiter",
            "Allrounder", "Helfer", "Unterhaltsreinigung", "Service", "Logistik", "Chauffeur", "Verkauf"]
EXTRA_IDS = ["4e8636bd-e15a-4a27-9500-9b4ad122dcbb"]  # the ERP ad the user pointed at


def main(per_search: int = 30, max_total: int = 600) -> None:
    RAW.mkdir(exist_ok=True)
    have = {p.stem for p in RAW.glob("*.json")}
    src = JobRoom()
    ids: list[str] = list(EXTRA_IDS)
    searches = [([], [{"type": "CHISCO3", "value": c}]) for c in CODES] + [([k], []) for k in KEYWORDS]
    for kws, codes in searches:
        body = {"onlineSince": 30, "displayRestricted": False, "cantonCodes": [], "keywords": kws,
                "professionCodes": codes, "communalCodes": []}
        try:
            items = src.post(SEARCH, params={"page": 0, "size": 100, "sort": "date_desc"}, json=body,
                             headers={"Accept": "application/json"}).json()
        except Exception as exc:  # noqa: BLE001
            print("search failed", kws, codes, exc)
            continue
        n = 0
        for it in items:
            ad = it.get("jobAdvertisement") or it
            if ad.get("id") and ad["id"] not in ids:
                ids.append(ad["id"])
                n += 1
                if n >= per_search:
                    break
        print("search", kws or codes, "->", n, flush=True)
    todo = [i for i in ids if i not in have][: max(0, max_total - len(have))]
    print(len(ids), "ids,", len(todo), "to download", flush=True)
    for k, ad_id in enumerate(todo):
        try:
            data = src.get(DETAIL.format(id=ad_id), headers={"Accept": "application/json"}).json()
        except Exception as exc:  # noqa: BLE001
            print("detail failed", ad_id, exc)
            continue
        (RAW / f"{ad_id}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        if k % 25 == 0:
            print("downloaded", k, flush=True)
    print("done", len(list(RAW.glob("*.json"))), "ads in raw/")


if __name__ == "__main__":
    main(*[int(a) for a in sys.argv[1:3]])
