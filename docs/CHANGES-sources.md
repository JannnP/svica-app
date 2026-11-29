# More job sources (2026-11-29)

Files this round changed, so parallel work can avoid clashes. Nothing outside `modules/jobs/sources/`,
`tests/` and `README.md` (job sites table only) was touched.

## New
- `modules/jobs/sources/sitemap_site.py`: `SitemapSite` reads employer/agency sites from their job sitemap and the
  schema.org JobPosting data on each ad page (fallbacks: itemprop markup, then page text). Follows robots.txt
  (incl. Crawl-delay), caches sitemaps 6 h, skips skilled titles guessed from the ad address using the matcher's own
  `rules/titles.json` (read live, so rule edits apply), reads entry-level titles first, max 30 new ads per site per scan.
  Drops share buttons ("WhatsApp" there looked like a scam sign), sets a language for very short ads, picks the
  canton from town, then postcode, then the ad's region field.
- `tests/test_sitemap_sources.py` + fixtures `tests/fixtures/{mcdonalds,coop,migros,manpower}_ad.html` (trimmed real pages).

## Changed
- `modules/jobs/sources/sites.json`: new `sitemap_sites` list: McDonald's (English pages), Lidl, Coop, Migros group,
  Randstad, Manpower.
- `modules/jobs/sources/__init__.py`: `all_sources()` adds `sitemap_sources()`.
- `modules/jobs/sources/assisted.py`: Adecco and agrarjobs.ch (bookmark sites; their terms forbid robots).
- `README.md`: job sites table.

## Checked and left out
- Adecco (terms: no other means than the website), agrarjobs.ch (terms: no use outside the site): bookmark only.
- Aldi Suisse, coop.ch main site, mcdonalds.ch main site: block automatic visitors. Swissport: global sitemap, few Swiss ads.
- jobscout24, CH Media boards (ostjob, zentraljob, myjob): not checked in depth; candidates for later.

## Noticed outside my area
- `regions.CANTON_RE` matches "AG" in company names ("MANPOWER AG ist ...") and so can give ads canton Aargau when the
  town is unknown. My sources avoid it by finding the canton first; Job-Room/PROMAN/bookmark ads may still hit it.
- `rules/titles.json` has no "Verkäufer/in" in the entry list and no "Automatiker" in the skilled list.
