"""Job-Room parsing against trimmed real API answers saved on 2026-11-26 (tests/fixtures/)."""
import json
from pathlib import Path

from modules.jobs.matcher import score
from modules.jobs.sources import SearchQuery
from modules.jobs.sources.jobroom import JobRoom, parse_item

FIX = Path(__file__).resolve().parent / "fixtures"
SEARCH = json.loads((FIX / "jobroom_search.json").read_text(encoding="utf-8"))
DETAIL = json.loads((FIX / "jobroom_detail.json").read_text(encoding="utf-8"))


def test_real_search_item_fields():
    lst = parse_item(SEARCH[0])
    assert lst.source_id == "5ea402e6-f377-4510-9ec3-be219e91bb99"
    assert lst.title == "Servicefachkraft"
    assert lst.company == "Hotel - Restaurant Bänklialp"
    assert lst.location == "6390 Engelberg" and lst.canton == "OW"
    assert (lst.lat, lst.lon) == (46.816, 8.404)
    assert lst.posted == "2026-11-26"
    assert lst.url == "https://www.job-room.ch/job-search/5ea402e6-f377-4510-9ec3-be219e91bb99"
    assert "<em>" not in lst.text
    # spoken INTERMEDIATE, written BASIC -> the higher one counts
    assert "German B1 required" in lst.text
    assert score(lst, set()).bucket == "hidden"


def test_regional_language_code_is_understood():
    lst = parse_item(SEARCH[1])  # languageSkills include "de-ch" PROFICIENT
    assert lst.text.count("fluent German required") >= 1
    assert score(lst, set()).bucket == "hidden"


def test_detail_answer_is_unwrapped_and_markdown_cleaned():
    lst = parse_item(DETAIL)  # the per-ad API answer has no "jobAdvertisement" wrapper
    assert lst.source_id == "23b204f0-2f27-4941-b08c-d9e270c4ca6e"
    assert len(lst.text) > 1000
    assert "**" not in lst.text and "![" not in lst.text and "\\|" not in lst.text


class _Resp:
    def __init__(self, data):
        self._data = data

    def json(self):
        return self._data


def test_fetch_reads_full_text_of_new_ads_only(monkeypatch):
    src = JobRoom()
    gets = []
    monkeypatch.setattr(src, "post", lambda url, **kw: _Resp(SEARCH))
    monkeypatch.setattr(src, "get", lambda url, **kw: gets.append(url) or _Resp(DETAIL))
    known = {SEARCH[0]["jobAdvertisement"]["id"]}
    out = src.fetch(SearchQuery(keywords=["Hotel"]), known)
    assert len(out) == 2 and len(gets) == 2
    assert all("/jobadservice/api/jobAdvertisements/" in u for u in gets)
    assert SEARCH[0]["jobAdvertisement"]["id"] not in {l.source_id for l in out}


def test_fetch_keeps_snippet_when_detail_fails(monkeypatch):
    src = JobRoom()
    monkeypatch.setattr(src, "post", lambda url, **kw: _Resp(SEARCH[:1]))

    def boom(url, **kw):
        raise ConnectionError("down")

    monkeypatch.setattr(src, "get", boom)
    out = src.fetch(SearchQuery(keywords=["Hotel"]), set())
    assert [l.title for l in out] == ["Servicefachkraft"]
