"""Sites whose rules forbid automatic reading. The app builds searches for you to open;
the 'Send to SVICA' bookmark sends the ads you are looking at back for scoring."""
from __future__ import annotations

from urllib.parse import quote_plus

from modules.jobs.regions import CANTONS
from modules.jobs.sources import SearchQuery, Source


class Assisted(Source):
    mode = "assisted"

    def __init__(self, id, name, homepage, url_template, note, location_param=True,
                 group="main", why="", hiring_months=(), hiring_text=""):
        super().__init__()
        self.id, self.name, self.homepage, self.url_template, self.note = id, name, homepage, url_template, note
        self.location_param = location_param
        # For the Other sites page: how often it is worth checking ("main" | "season" | "later"),
        # one line on why it matters to this group, and for seasonal sites the months they hire in.
        self.group, self.why = group, why
        self.hiring_months, self.hiring_text = tuple(hiring_months), hiring_text

    @property
    def has_search(self) -> bool:
        return "{kw}" in self.url_template

    def search_url(self, kw: str, place: str = "") -> str:
        """The site's search for one word (and one place, if the site takes a place)."""
        if not self.has_search:
            return self.url_template
        place = place if self.location_param else ""
        return self.url_template.format(kw=quote_plus(kw), loc=quote_plus(place))

    def search_urls(self, query: SearchQuery) -> list[tuple[str, str]]:
        if not self.has_search:  # a site without a search link: one plain link
            return [(self.name, self.url_template)]
        places = [CANTONS[c]["name"] for c in query.cantons] if (query.cantons and self.location_param) else [""]
        return [(kw + (f" in {place}" if place else ""), self.search_url(kw, place))
                for kw in query.keywords for place in places]


def assisted_sources() -> list[Assisted]:
    return [
        Assisted("jobsch", "jobs.ch", "https://www.jobs.ch/en/",
                 "https://www.jobs.ch/en/vacancies/?term={kw}&location={loc}",
                 "Largest Swiss job board. Its rules forbid bots, so you browse and send ads with the bookmark.",
                 group="main", why="Biggest Swiss job board. Start here."),
        Assisted("jobup", "jobup.ch", "https://www.jobup.ch/en/",
                 "https://www.jobup.ch/en/jobs/?term={kw}&location={loc}",
                 "Same owner as jobs.ch, focused on French-speaking Switzerland.",
                 group="main", why="Same company as jobs.ch, for the French-speaking west (Geneva, Vaud, Valais)."),
        Assisted("adecco", "Adecco", "https://www.adecco.com/de-ch/jobsuche",
                 "https://www.adecco.com/de-ch/jobsuche?jobTitle={kw}",
                 "Largest Swiss staffing agency (about 4900 ads, many temporary warehouse, factory and cleaning jobs). "
                 "Its terms forbid reading the site by any other means than the website, so you browse and send "
                 "ads with the bookmark.", location_param=False,
                 group="main", why="Biggest temp agency: warehouse, factory and cleaning jobs that need no Swiss diploma."),
        Assisted("agrarjobs", "agrarjobs.ch (farm jobs)", "https://www.agrarjobs.ch/de/jobs/",
                 "https://www.agrarjobs.ch/de/jobs/",
                 "Swiss farm job board (Agrarmedien): farm workers, harvest, agricultural logistics. Small (about 60 "
                 "ads). Its terms forbid using the ads outside the site, so this is a plain link for the bookmark.",
                 location_param=False,
                 group="season", why="Farm and harvest work. Small board, about 60 ads.",
                 hiring_months=(2, 3, 4, 5), hiring_text="February to May"),
        Assisted("hotelcareer", "hotelcareer.ch", "https://www.hotelcareer.ch/",
                 "https://www.hotelcareer.ch/jobs/stellenangebote?taetigkeiten={kw}&input_ort={loc}",
                 "Hotel and restaurant jobs (StepStone group). Has a seasonal-contract filter on the site.",
                 group="main", why="Hotel and restaurant jobs, often with staff housing. Has a seasonal-contract filter."),
        Assisted("indeed", "Indeed Switzerland", "https://ch.indeed.com/",
                 "https://ch.indeed.com/jobs?q={kw}&l={loc}&lang=en",
                 "Collects ads from many sites; check the original employer before applying.",
                 group="main", why="Collects ads from many sites, so some repeat. Apply on the employer's own page."),
        Assisted("eures", "EURES (EU job portal)", "https://eures.europa.eu/",
                 "https://europa.eu/eures/portal/jv-se/search?page=1&resultsPerPage=50&orderBy=BEST_MATCH&locationCodes=ch&keywordsEverywhere={kw}&lang=en",
                 "The EU's job mobility portal; Swiss ads there mostly come from Job-Room.", location_param=False,
                 group="later", why="Swiss ads here mostly repeat Job-Room, which SVICA already reads by itself."),
        Assisted("coople", "Coople (hourly and temp work)", "https://www.coople.com/ch/en/",
                 "https://www.coople.com/ch/en/workers/hospitality-jobs",
                 "Swiss app for short hotel, restaurant, event and logistics shifts; usually no interview. The job list "
                 "is only visible after you sign up in the Coople Jobs app, so this is a plain link.", location_param=False,
                 group="later", why="Hourly hotel, event and warehouse shifts. Needs the Coople app and a Swiss address, so for after you move."),
        Assisted("skijobs", "SkiJobs.com / Natives (ski season)", "https://www.natives.co.uk/",
                 "https://www.skijobs.com/jobs/search?q={kw}&l=Switzerland",
                 "English-language ski-season jobs (chalet hosts, kitchen porters, bar staff). Natives.co.uk sends "
                 "its job list here. Search in English words, e.g. 'kitchen' or 'chalet'.", location_param=False,
                 group="season", why="Ski-season jobs in English: chalet host, kitchen porter, bar staff. Search in English words.",
                 hiring_months=(8, 9, 10), hiring_text="August to October"),
        Assisted("bestskijobs", "BestSkiJobs Switzerland", "https://www.bestskijobs.co.uk/",
                 "https://www.bestskijobs.co.uk/switzerland.php",
                 "UK board for ski-season jobs in Swiss resorts, in English. Plain link: the site checks visitors "
                 "before showing the page.", location_param=False,
                 group="season", why="Ski-resort jobs in Switzerland, advertised in English.",
                 hiring_months=(8, 9, 10), hiring_text="August to October"),
        Assisted("svgroup", "SV Group (restaurants, hotels)", "https://jobs.sv-group.com/",
                 "https://jobs.sv-group.com/search/?q=&locationsearch=&searchResultView=LIST&locale=de_CH&facetFilters=%7B%22jobLocationCountry%22%3A%5B%22Schweiz%22%5D%7D&pageNumber=0",
                 "Staff restaurants, hotels and catering. robots.txt allows reading (10 s between requests), but its "
                 "terms of use ask for written permission before reusing content, so this is a plain link.",
                 location_param=False,
                 group="main", why="Many kitchen, service and housekeeping jobs; no diploma needed for most."),
        Assisted("gigroup", "Gi Group (temp agency)", "https://ch.gigroup.com/job-offers/",
                 "https://ch.gigroup.com/job-offers/",
                 "Temp agency (ex Kelly Services Switzerland). Checked: robots.txt blocks only a pagination script, but the job list has no sitemap and loads through that script, so it cannot be read politely. Plain link.",
                 location_param=False, group="later", why="Temp warehouse, industry and hospitality jobs; second agency to check after Adecco."),
        Assisted("dasteam", "dasteam ag (temp agency, via jobs.ch)", "https://www.jobs.ch/en/companies/93275-dasteam-ag/",
                 "https://www.jobs.ch/en/companies/93275-dasteam-ag/",
                 "Temp agency (mostly construction and industry). Its own site dasteam.ch has a broken certificate, so use its ads on jobs.ch.",
                 location_param=False, group="main", why="Industry, logistics and helper jobs."),
        Assisted("aldi", "ALDI SUISSE", "https://www.jobs.aldi.ch/",
                 "https://www.jobs.aldi.ch/",
                 "Shop and warehouse jobs. The career site is a SAP SuccessFactors page without a job sitemap, so this is a plain link.",
                 location_param=False, group="later", why="Shop staff and warehouse jobs, often with German needed."),
        Assisted("fenaco", "Volg / LANDI / fenaco (jobs.fenaco.com)", "https://jobs.fenaco.com/",
                 "https://jobs.fenaco.com/",
                 "One job site for Volg, LANDI and the rest of fenaco (village shops, garden centres, logistics). robots.txt allows reading, but the list pages are paged by a script, so only the first 6 ads could be read; plain link.",
                 location_param=False, group="later", why="Village shop, garden-centre and logistics jobs outside the big cities; German needed."),
        Assisted("manor", "Manor", "https://careers.manor.ch/de/offene-stellen",
                 "https://careers.manor.ch/de/offene-stellen",
                 "Department stores and restaurants. The job sitemap lists only category pages, the ads themselves load by script; plain link.",
                 location_param=False, group="later", why="Sales and restaurant jobs in town centres."),
        Assisted("compass", "Compass Group / Eurest", "https://jobs.compass-group.ch/",
                 "https://jobs.compass-group.ch/",
                 "Staff canteens and contract catering. Same job platform as fenaco: no sitemap and the list is paged by a script; plain link.",
                 location_param=False, group="later", why="Kitchen assistant and service jobs in canteens; regular hours."),
        Assisted("iss", "ISS (cleaning)", "https://www.ch.issworld.com/de-ch/karriere/offene-stellen",
                 "https://www.ch.issworld.com/de-ch/karriere/offene-stellen",
                 "Cleaning and facility services; many part-time ads. The ads sit on a talent-soft portal behind a login page, so this is a plain link.",
                 location_param=False, group="later", why="Cleaning jobs that need no German; mostly part-time."),
        Assisted("planzer", "Planzer (logistics)", "https://www.jobs.ch/en/companies/3268-planzer/",
                 "https://www.jobs.ch/en/companies/3268-planzer/",
                 "Warehouse and transport. planzer.ch shows a bot check (Cloudflare) to automatic visitors, which SVICA does not work around, so use its ads on jobs.ch.",
                 location_param=False, group="later", why="Warehouse and sorting jobs."),
        Assisted("jungfrau", "Jungfraubahnen", "https://www.jungfrau.ch/de-ch/karriere/offene-stellen/",
                 "https://www.jungfrau.ch/de-ch/karriere/offene-stellen/",
                 "Tourism, catering and helper jobs (staff housing often offered). Ads are on an Umantis portal with no sitemap; plain link.",
                 location_param=False, group="season", why="Tourism, catering and helper jobs."),
        Assisted("dpd", "DPD Switzerland", "https://www.dpd.com/ch/de/ueber-uns/dpd-karriere/",
                 "https://recruitingapp-2822.umantis.com/Jobs/All?lang=ger",
                 "Parcel sorting and delivery. Ads are on an Umantis portal (robots.txt allows it) that has no sitemap and pages by tokens; plain link.",
                 location_param=False, group="later", why="Parcel sorting and delivery."),
        Assisted("galliker", "Galliker (logistics)", "https://www.galliker.com/jobs-karriere",
                 "https://www.galliker.com/jobs-karriere",
                 "Warehouse and logistics. The job list loads from a b-ite portal and the site's sitemap has no ads; plain link.",
                 location_param=False, group="later", why="Warehouse and logistics."),
        Assisted("agrojobs", "Agro-Jobs", "https://www.agro-jobs.ch/",
                 "https://www.agro-jobs.ch/search?keyword={kw}",
                 "Swiss farm job board. Its robots.txt only addresses Googlebot and its terms page could not be read, so automatic reading is left off: open the list yourself and use the bookmark.",
                 location_param=False, group="season", why="Farm and seasonal jobs; housing sometimes offered.",
                 hiring_months=(2, 3, 4, 5), hiring_text="February to May"),
        Assisted("agrimpuls", "Agrimpuls (farm workers from abroad)", "https://www.agrimpuls.ch/de/angebot/arbeitskraefte",
                 "https://www.agrimpuls.ch/de/angebot/arbeitskraefte",
                 "Service of the Swiss farmers' union that helps foreign farm workers find a farm. It has no job list of its own: read how it works and contact the service.",
                 location_param=False, group="season", why="Swiss farmers' union service that places foreign farm workers.",
                 hiring_months=(2, 3, 4, 5), hiring_text="February to May"),
        Assisted("gastrohoteljobs", "Gastro Hotel Jobs", "https://gastrohoteljobs.ch/de/",
                 "https://gastrohoteljobs.ch/de/gastgewerbe-tourismus/jobs",
                 "Large hotel and restaurant board (thousands of ads, also in English). robots.txt and a public sitemap exist, but its terms forbid crawling and scraping, so this is a plain link for the bookmark.",
                 location_param=False, group="season", why="Kitchen, hotel and housekeeping jobs; filter for season and staff housing on the site.",
                 hiring_months=(8, 9, 10, 11), hiring_text="August to November"),
        Assisted("hoteljob", "Hoteljob.ch", "https://hoteljob.ch/",
                 "https://hoteljob.ch/",
                 "Hotel staff board run by the Hotelcareer group (same operator as hotelcareer.ch, which forbids bots). Plain link for the bookmark.",
                 location_param=False, group="season", why="Hotel staff board.",
                 hiring_months=(8, 9, 10, 11), hiring_text="August to November"),
        Assisted("zalp", "Z'Alp (alpine farms)", "https://zalp.ch/stellenboerse/alpstellen",
                 "https://zalp.ch/stellenboerse/alpstellen",
                 "Jobs on alpine farms (Alpstellen) and people looking for alp work (Alppersonal). No job sitemap and ads have no JobPosting data; plain link.",
                 location_param=False, group="season", why="Work on alpine farms; housing depends on the ad.",
                 hiring_months=(4, 5), hiring_text="April to May"),
        Assisted("accor", "Accor Careers", "https://careers.accor.com/global/en/jobs",
                 "https://careers.accor.com/global/en/jobs",
                 "Hotel cleaning and kitchen jobs in Accor hotels in Switzerland. Its robots.txt forbids the job search pages (/jobs?*), so open them yourself and use the bookmark.",
                 location_param=False, group="season", why="Hotel cleaning and kitchen; housing depends on the hotel.",
                 hiring_months=(8, 9, 10, 11), hiring_text="August to November"),
    ]
