"""Sites whose rules forbid automatic reading. The app builds searches for you to open;
the 'Send to SVICA' bookmark sends the ads you are looking at back for scoring."""
from __future__ import annotations

from urllib.parse import quote_plus

from modules.jobs.regions import CANTONS
from modules.jobs.sources import SearchQuery, Source


class Assisted(Source):
    mode = "assisted"

    def __init__(self, id, name, homepage, url_template, note, location_param=True):
        super().__init__()
        self.id, self.name, self.homepage, self.url_template, self.note = id, name, homepage, url_template, note
        self.location_param = location_param

    def search_urls(self, query: SearchQuery) -> list[tuple[str, str]]:
        if "{kw}" not in self.url_template:  # a site without a search link: one plain link
            return [(self.name, self.url_template)]
        places = [CANTONS[c]["name"] for c in query.cantons] if (query.cantons and self.location_param) else [""]
        out = []
        for kw in query.keywords:
            for place in places:
                url = self.url_template.format(kw=quote_plus(kw), loc=quote_plus(place))
                label = kw + (f" in {place}" if place else "")
                out.append((label, url))
        return out


def assisted_sources() -> list[Assisted]:
    return [
        Assisted("jobsch", "jobs.ch", "https://www.jobs.ch/en/",
                 "https://www.jobs.ch/en/vacancies/?term={kw}&location={loc}",
                 "Largest Swiss job board. Its rules forbid bots, so you browse and send ads with the bookmark."),
        Assisted("jobup", "jobup.ch", "https://www.jobup.ch/en/",
                 "https://www.jobup.ch/en/jobs/?term={kw}&location={loc}",
                 "Same owner as jobs.ch, focused on French-speaking Switzerland."),
        Assisted("adecco", "Adecco", "https://www.adecco.com/de-ch/jobsuche",
                 "https://www.adecco.com/de-ch/jobsuche?jobTitle={kw}",
                 "Largest Swiss staffing agency (about 4900 ads, many temporary warehouse, factory and cleaning jobs). "
                 "Its terms forbid reading the site by any other means than the website, so you browse and send "
                 "ads with the bookmark.", location_param=False),
        Assisted("agrarjobs", "agrarjobs.ch (farm jobs)", "https://www.agrarjobs.ch/de/jobs/",
                 "https://www.agrarjobs.ch/de/jobs/",
                 "Swiss farm job board (Agrarmedien): farm workers, harvest, agricultural logistics. Small (about 60 "
                 "ads). Its terms forbid using the ads outside the site, so this is a plain link for the bookmark.",
                 location_param=False),
        Assisted("hotelcareer", "hotelcareer.ch", "https://www.hotelcareer.ch/",
                 "https://www.hotelcareer.ch/jobs/stellenangebote?taetigkeiten={kw}&input_ort={loc}",
                 "Hotel and restaurant jobs (StepStone group). Has a seasonal-contract filter on the site."),
        Assisted("indeed", "Indeed Switzerland", "https://ch.indeed.com/",
                 "https://ch.indeed.com/jobs?q={kw}&l={loc}&lang=en",
                 "Collects ads from many sites; check the original employer before applying."),
        Assisted("eures", "EURES (EU job portal)", "https://eures.europa.eu/",
                 "https://europa.eu/eures/portal/jv-se/search?page=1&resultsPerPage=50&orderBy=BEST_MATCH&locationCodes=ch&keywordsEverywhere={kw}&lang=en",
                 "The EU's job mobility portal; Swiss ads there mostly come from Job-Room.", location_param=False),
        Assisted("coople", "Coople (hourly and temp work)", "https://www.coople.com/ch/en/",
                 "https://www.coople.com/ch/en/workers/hospitality-jobs",
                 "Swiss app for short hotel, restaurant, event and logistics shifts; usually no interview. The job list "
                 "is only visible after you sign up in the Coople Jobs app, so this is a plain link.", location_param=False),
        Assisted("skijobs", "SkiJobs.com / Natives (ski season)", "https://www.natives.co.uk/",
                 "https://www.skijobs.com/jobs/search?q={kw}&l=Switzerland",
                 "English-language ski-season jobs (chalet hosts, kitchen porters, bar staff). Natives.co.uk sends "
                 "its job list here. Search in English words, e.g. 'kitchen' or 'chalet'.", location_param=False),
        Assisted("bestskijobs", "BestSkiJobs Switzerland", "https://www.bestskijobs.co.uk/",
                 "https://www.bestskijobs.co.uk/switzerland.php",
                 "UK board for ski-season jobs in Swiss resorts, in English. Plain link: the site checks visitors "
                 "before showing the page.", location_param=False),
    ]
