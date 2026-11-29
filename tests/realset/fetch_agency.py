"""Download current PROMAN ads for the labelled test set (appends new ones to agency_ads.jsonl).

    .venv/Scripts/python -m tests.realset.fetch_agency
"""
from __future__ import annotations

import json
from dataclasses import asdict

from modules.jobs.sources import SearchQuery
from modules.jobs.sources import html_site
from modules.jobs.sources.html_site import HtmlSite, load_site_configs
from tests.realset.load import AGENCY


def main() -> None:
    have = set()
    if AGENCY.exists():
        have = {json.loads(l)["source_id"] for l in AGENCY.read_text(encoding="utf-8").splitlines() if l.strip()}
    html_site.MAX_NEW_ADS_PER_SCAN = 200
    for cfg in load_site_configs():
        ads = HtmlSite(cfg).fetch(SearchQuery(), have)
        with AGENCY.open("a", encoding="utf-8") as f:
            for a in ads:
                f.write(json.dumps(asdict(a), ensure_ascii=False) + "\n")
        print(cfg["id"], len(ads), "new ads")


if __name__ == "__main__":
    main()
