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
    ]
