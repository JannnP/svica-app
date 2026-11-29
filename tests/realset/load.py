"""Loads the labelled real-ad test set: Job-Room ads from raw/*.json and agency ads from agency_ads.jsonl."""
from __future__ import annotations

import json
from pathlib import Path

from modules.jobs.models import Listing
from modules.jobs.sources.jobroom import parse_item

HERE = Path(__file__).resolve().parent
RAW = HERE / "raw"
AGENCY = HERE / "agency_ads.jsonl"
LABELS = HERE / "labels.json"


def load_ads() -> list[Listing]:
    out = []
    for p in sorted(RAW.glob("*.json")):
        lst = parse_item(json.loads(p.read_text(encoding="utf-8")))
        if lst:
            out.append(lst)
    if AGENCY.exists():
        for line in AGENCY.read_text(encoding="utf-8").splitlines():
            if line.strip():
                out.append(Listing(**json.loads(line)))
    return out


def load_labels() -> dict[str, dict]:
    return json.loads(LABELS.read_text(encoding="utf-8")) if LABELS.exists() else {}
