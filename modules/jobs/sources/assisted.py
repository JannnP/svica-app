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
        Assisted("swisspost", "Swiss Post", "https://job.post.ch/search?locale=en_US",
                 "https://job.post.ch/search?locale=en_US",
                 "Parcel sorting, delivery and logistics. The job board's own robots.txt and terms were not checked, "
                 "so this is a plain link.", location_param=False,
                 group="main", why="Sorting and delivery jobs; German is usually needed for delivery."),
        Assisted("gigroup", "Gi Group (temp agency)", "https://ch.gigroup.com/job-offers/",
                 "https://ch.gigroup.com/job-offers/",
                 "Temp agency (ex Kelly Services Switzerland). Its robots.txt blocks many bots and its sitemap was not "
                 "verified, so this is a plain link.", location_param=False,
                 group="later", why="Temp warehouse, industry and hospitality jobs; second agency to check after Adecco."),
        Assisted("jobsch-aldi", "ALDI SUISSE (via jobs.ch)", "https://www.jobs.ch/en/vacancies/?term=ALDI",
                 "https://www.jobs.ch/en/vacancies/?term=ALDI",
                 "Shop and warehouse jobs. Aldi's own career site was not checked; jobs.ch lists its ads.",
                 location_param=False, group="later", why="Shop staff and warehouse jobs, often with German needed."),
        Assisted("jobsch-volg", "Volg (via jobs.ch)", "https://www.jobs.ch/de/firmen/c6084890-4d94-4289-af3c-ee6f7a8223d8-volg-konsumwaren-ag/",
                 "https://www.jobs.ch/de/firmen/c6084890-4d94-4289-af3c-ee6f7a8223d8-volg-konsumwaren-ag/",
                 "Village shops across German-speaking Switzerland.", location_param=False,
                 group="later", why="Village shop jobs outside the big cities; German needed."),
        Assisted("jobsch-landi", "LANDI / fenaco (via jobs.ch)", "https://www.jobs.ch/en/vacancies/?term=LANDI",
                 "https://www.jobs.ch/en/vacancies/?term=LANDI",
                 "Farm shops, garden centres and logistics (fenaco group).", location_param=False,
                 group="later", why="Garden, farm-shop and logistics jobs in rural areas."),
        Assisted("jobsch-manor", "Manor (via jobs.ch)", "https://www.jobs.ch/en/companies/27602-manor-ag/vacancies/",
                 "https://www.jobs.ch/en/companies/27602-manor-ag/vacancies/",
                 "Department stores and restaurants.", location_param=False,
                 group="later", why="Sales and restaurant jobs in town centres."),
        Assisted("jobsch-compass", "Compass Group / Eurest (via jobs.ch)", "https://www.jobs.ch/en/vacancies/?term=Compass+Group",
                 "https://www.jobs.ch/en/vacancies/?term=Compass+Group",
                 "Staff canteens and contract catering.", location_param=False,
                 group="later", why="Kitchen assistant and service jobs in canteens; regular hours."),
        Assisted("jobsch-iss", "ISS (cleaning, via jobs.ch)", "https://www.jobs.ch/en/companies/12790-iss-schweiz-ag",
                 "https://www.jobs.ch/en/companies/12790-iss-schweiz-ag",
                 "Cleaning and facility services; many part-time ads with a few hours a week.", location_param=False,
                 group="later", why="Cleaning jobs that need no German; mostly part-time."),
        Assisted("jobsch-planzer", "Planzer (logistics, via jobs.ch)", "https://www.jobs.ch/en/companies/3268-planzer/",
                 "https://www.jobs.ch/en/companies/3268-planzer/",
                 "Warehouse and transport.", location_param=False,
                 group="later", why="Warehouse and sorting jobs."),
        Assisted("hotelgastrojobs", "HotelGastroJobs", "https://www.hotelgastrojobs.ch/", "https://www.hotelgastrojobs.ch/",
                 "Plain link to the site's start page. Rules not checked and no automatic reading; open the job list there and use the bookmark.",
                 location_param=False, group="season", why="Kitchen, cleaning and hotel jobs; winter 2026/27 ads often include room and board."),
        Assisted("agrojobs", "Agro-Jobs", "https://www.agro-jobs.ch/", "https://www.agro-jobs.ch/",
                 "Plain link to the site's start page. Rules not checked and no automatic reading; open the job list there and use the bookmark.",
                 location_param=False, group="season", why="Farm and seasonal jobs; housing sometimes offered."),
        Assisted("agrimpuls", "Agrimpuls (farm workers from abroad)", "https://www.agrimpuls.ch/", "https://www.agrimpuls.ch/",
                 "Plain link to the site's start page. Rules not checked and no automatic reading; open the job list there and use the bookmark.",
                 location_param=False, group="season", why="Swiss farmers' union service that places foreign farm workers."),
        Assisted("gastrohoteljobs", "Gastro Hotel Jobs", "https://www.gastrohoteljobs.ch/", "https://www.gastrohoteljobs.ch/",
                 "Plain link to the site's start page. Rules not checked and no automatic reading; open the job list there and use the bookmark.",
                 location_param=False, group="season", why="Kitchen, hotel and housekeeping jobs."),
        Assisted("davoshotels", "Davos Mountain Hotels", "https://www.davosmountainhotels.ch/", "https://www.davosmountainhotels.ch/",
                 "Plain link to the site's start page. Rules not checked and no automatic reading; open the job list there and use the bookmark.",
                 location_param=False, group="season", why="Hotels and restaurants in Davos; staff housing possible within the group."),
        Assisted("hoteljob", "Hoteljob", "https://www.hoteljob.ch/", "https://www.hoteljob.ch/",
                 "Plain link to the site's start page. Rules not checked and no automatic reading; open the job list there and use the bookmark.",
                 location_param=False, group="season", why="Hotel staff board."),
        Assisted("dkbergbahnen", "Davos Klosters Bergbahnen", "https://www.davosklostersmountains.ch/", "https://www.davosklostersmountains.ch/",
                 "Plain link to the site's start page. Rules not checked and no automatic reading; open the job list there and use the bookmark.",
                 location_param=False, group="season", why="Ski-lift and seasonal jobs; housing possible within the group."),
        Assisted("zalp", "Z'Alp (alpine farms)", "https://www.zalp.ch/", "https://www.zalp.ch/",
                 "Plain link to the site's start page. Rules not checked and no automatic reading; open the job list there and use the bookmark.",
                 location_param=False, group="season", why="Work on alpine farms; housing depends on the ad."),
        Assisted("zfv", "ZFV (canteens, hotels)", "https://www.zfv.ch/", "https://www.zfv.ch/",
                 "Plain link to the site's start page. Rules not checked and no automatic reading; open the job list there and use the bookmark.",
                 location_param=False, group="main", why="Canteens, kitchen and hotels."),
        Assisted("dasteam", "Das Team (temp agency)", "https://www.dasteam.ch/", "https://www.dasteam.ch/",
                 "Plain link to the site's start page. Rules not checked and no automatic reading; open the job list there and use the bookmark.",
                 location_param=False, group="main", why="Industry, logistics and helper jobs."),
        Assisted("honegger", "Honegger (building cleaning)", "https://www.honegger.ch/", "https://www.honegger.ch/",
                 "Plain link to the site's start page. Rules not checked and no automatic reading; open the job list there and use the bookmark.",
                 location_param=False, group="later", why="Building cleaning."),
        Assisted("bellfood", "Bell Food Group", "https://www.bellfoodgroup.com/", "https://www.bellfoodgroup.com/",
                 "Plain link to the site's start page. Rules not checked and no automatic reading; open the job list there and use the bookmark.",
                 location_param=False, group="later", why="Food production, packing and cleaning."),
        Assisted("galliker", "Galliker (logistics)", "https://www.galliker.com/", "https://www.galliker.com/",
                 "Plain link to the site's start page. Rules not checked and no automatic reading; open the job list there and use the bookmark.",
                 location_param=False, group="later", why="Warehouse and logistics."),
        Assisted("dpd", "DPD Switzerland", "https://www.dpd.com/ch/", "https://www.dpd.com/ch/",
                 "Plain link to the site's start page. Rules not checked and no automatic reading; open the job list there and use the bookmark.",
                 location_param=False, group="later", why="Parcel sorting and delivery."),
        Assisted("spar", "SPAR Switzerland", "https://www.spar.ch/", "https://www.spar.ch/",
                 "Plain link to the site's start page. Rules not checked and no automatic reading; open the job list there and use the bookmark.",
                 location_param=False, group="later", why="Shop work and shelf filling."),
        Assisted("denner", "Denner", "https://www.denner.ch/", "https://www.denner.ch/",
                 "Plain link to the site's start page. Rules not checked and no automatic reading; open the job list there and use the bookmark.",
                 location_param=False, group="later", why="Shop work and logistics."),
        Assisted("jungfrau", "Jungfraubahnen", "https://www.jungfrau.ch/", "https://www.jungfrau.ch/",
                 "Plain link to the site's start page. Rules not checked and no automatic reading; open the job list there and use the bookmark.",
                 location_param=False, group="season", why="Tourism, catering and helper jobs."),
        Assisted("zermatt", "Zermatt Bergbahnen", "https://www.matterhornparadise.ch/", "https://www.matterhornparadise.ch/",
                 "Plain link to the site's start page. Rules not checked and no automatic reading; open the job list there and use the bookmark.",
                 location_param=False, group="season", why="Ski area and tourism jobs."),
        Assisted("accor", "Accor Careers", "https://careers.accor.com/", "https://careers.accor.com/",
                 "Plain link to the site's start page. Rules not checked and no automatic reading; open the job list there and use the bookmark.",
                 location_param=False, group="season", why="Hotel cleaning and kitchen; housing depends on the hotel."),
    ]
