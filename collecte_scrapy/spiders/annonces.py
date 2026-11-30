"""Spider : pagination de la place de marché, puis fiches des annonces."""
from urllib.parse import parse_qs, urlparse

import scrapy
from pydantic import ValidationError

from vigie.analyse import extraire_fiche, extraire_photos
from vigie.collecte import BASE_URL, USER_AGENT, ClientPoli
from vigie.modeles import Annonce


def _jeton(response):
    return response.xpath('//meta[@name="wouri-controle"]/@content').get()


class AnnoncesSpider(scrapy.Spider):
    name = "annonces"

    async def start(self):
        # On relit le vrai Crawl-delay (pas de valeur codée en dur) via le module commun.
        self.download_delay = max(ClientPoli("wouri", BASE_URL, USER_AGENT).crawl_delay(), 1)
        yield scrapy.Request(BASE_URL + "/annonces/", callback=self.parse_liste)

    def parse_liste(self, response):
        jeton = _jeton(response)
        if jeton:
            yield {"type": "controle", "url": response.url, "jeton": jeton}

        for href in response.css('a[href^="/annonce/"]::attr(href)').getall():
            yield response.follow(href, callback=self.parse_fiche)

        page = int(parse_qs(urlparse(response.url).query).get("page", ["1"])[0])
        for href in response.css('a[href*="page="]::attr(href)').getall():
            if href.endswith(f"page={page + 1}"):
                yield response.follow(href, callback=self.parse_liste)

    def parse_fiche(self, response):
        try:
            brut = extraire_fiche(response.text, response.url)
            annonce = Annonce(**brut)
            photos = extraire_photos(response.text, response.url)
        except (ValidationError, ValueError, KeyError) as erreur:
            self.logger.warning("Annonce rejetée %s : %s", response.url, erreur)
            yield {"type": "rejet", "url": response.url, "erreur": str(erreur)[:500]}
            return

        yield {"type": "controle", "url": response.url, "jeton": annonce.jeton}
        yield {"type": "annonce", "annonce": annonce.model_dump(mode="json"), "photos": photos}