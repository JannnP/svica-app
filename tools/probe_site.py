"""Check whether an employer's career site can be added as an automatic source. Run it on your own PC:

    python tools/probe_site.py https://jobs.example.ch/

It reads robots.txt, finds the job sitemap, opens one ad and looks for the JobPosting data Google reads.
It prints a draft entry for modules/jobs/sources/sites.json ("sitemap_sites") or says why not.
It does NOT read the site's terms of use: open them yourself and look for a ban on robots or automatic reading."""
from __future__ import annotations

import json
import re
import sys
from urllib.parse import urljoin, urlparse
from urllib.robotparser import RobotFileParser

import requests

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) SVICA-personal-job-search/1.0"


def get(url: str) -> requests.Response:
    r = requests.get(url, headers={"User-Agent": UA}, timeout=25)
    r.raise_for_status()
    return r


def main(base: str) -> int:
    root = f"{urlparse(base).scheme}://{urlparse(base).netloc}"
    rp = RobotFileParser(urljoin(root, "/robots.txt"))
    rp.read()
    print(f"robots.txt: crawl-delay {rp.crawl_delay(UA) or 'none'}; start page allowed: {rp.can_fetch(UA, base)}")
    sitemaps = rp.site_maps() or [urljoin(root, "/sitemap.xml")]
    urls: list[str] = []
    for sm in sitemaps[:5]:
        try:
            text = get(sm).text
        except Exception as exc:  # noqa: BLE001
            print(f"sitemap {sm}: {exc}")
            continue
        locs = re.findall(r"<loc>\s*([^<\s]+)\s*</loc>", text)
        print(f"sitemap {sm}: {len(locs)} addresses")
        urls += locs
    jobs = [u for u in urls if re.search(r"job|stelle|emploi|vacanc|career|karriere", u, re.I)]
    print(f"addresses that look like jobs: {len(jobs)}")
    if not jobs:
        print("-> No job addresses in the sitemap. Use a manual link instead.")
        return 1
    ad = next((u for u in jobs if not u.endswith(".xml")), jobs[0])
    if ad.endswith(".xml"):
        print(f"-> The sitemap is an index ({ad}); put it in 'sitemaps' and set 'sitemap_filter'.")
    else:
        print(f"example ad: {ad}; allowed by robots.txt: {rp.can_fetch(UA, ad)}")
        page = get(ad).text
        ld = re.findall(r'<script[^>]+application/ld\+json[^>]*>(.*?)</script>', page, re.S | re.I)
        has = any("JobPosting" in b for b in ld)
        print(f"JobPosting data on the ad page: {'yes' if has else 'NO (set text_selector in the entry)'}")
    host = urlparse(root).netloc.replace("www.", "")
    ident = re.sub(r"[^a-z0-9]+", "", host.split(".")[0].replace("jobs", "").replace("career", "")) or "site"
    print(json.dumps({
        "id": ident, "group": "company", "name": host, "company": host, "homepage": root + "/",
        "note": "Checked with tools/probe_site.py; confirm the terms of use allow reading.",
        "sitemaps": sitemaps[:1], "link_pattern": re.escape(urlparse(ad).path.rsplit("/", 1)[0] or "/") if jobs else "",
        "id_pattern": "/([^/]+)/?$", "enabled": False,
    }, indent=2))
    print("Edit link_pattern and id_pattern so the id is the last part of one ad address, then set enabled to true.")
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1]))
