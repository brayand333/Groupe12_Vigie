"""Middleware Scrapy : applique à Scrapy la politique de collecte de la Mission 1 (vigie.commun.Politesse).

Scrapy n'a donc pas de règles à lui : robots.txt, rythme, concurrence, Retry-After et journal `requetes` sont ceux de
tous les autres composants de la Vigie. (Dans les réglages : ROBOTSTXT_OBEY, RETRY_ENABLED et AUTOTHROTTLE sont coupés.)
"""
import asyncio
import logging
import time

from scrapy.exceptions import IgnoreRequest

from vigie.commun import ClientSync, Journal, Politesse, delai_apres_refus, regles
from vigie.commun.client import ESSAIS, STATUTS_REFUS, STATUTS_TEMPORAIRES

log = logging.getLogger("vigie.annonces")


class PolitesseMiddleware:
    def __init__(self, politesse, journal, essais=ESSAIS, dormir=asyncio.sleep, stats=None):
        self.politesse, self.journal, self.essais, self._dormir, self.stats = politesse, journal, essais, dormir, stats

    @classmethod
    def from_crawler(cls, crawler):
        cfg = crawler.settings.get("VIGIE_CFG")
        regle = regles(cfg)["wouri"]
        journal = Journal(cfg.base_donnees)
        politesse = Politesse(regle)
        # robots.txt est lu AVANT la première requête de Scrapy ; s'il répond 5xx, ErreurRobots arrête la collecte.
        client = ClientSync(regle, journal, politesse=politesse)
        try:
            client.assurer_robots()
        finally:
            client.close()
        return cls(politesse, journal, stats=crawler.stats)

    def _compter(self, cle):
        if self.stats:
            self.stats.inc_value(cle)

    # --- avant l'envoi ---------------------------------------------------------------------------------------------
    async def process_request(self, request, spider=None):
        if not self.politesse.autorise(request.url):
            self._compter("vigie/refuses_par_robots")
            raise IgnoreRequest(f"interdit par robots.txt : {request.url}")
        while True:      # un 429 reçu pendant l'attente vaut aussi pour cette requête : on réserve de nouveau
            vu = self.politesse.pauses_imposees
            attente = self.politesse.reserver()
            if attente > 0:
                await self._dormir(attente)
            if self.politesse.pauses_imposees == vu:
                return None

    # --- après la réponse ------------------------------------------------------------------------------------------
    def _reessayer(self, request, pause):
        essai = request.meta.get("vigie_essai", 0)
        self.politesse.imposer_pause(pause)
        if essai + 1 >= self.essais:
            return None
        neuve = request.copy()
        neuve.meta["vigie_essai"] = essai + 1
        neuve.dont_filter = True
        self._compter("vigie/reessais")
        return neuve

    def process_response(self, request, response, spider=None):
        duree = int(request.meta.get("download_latency", 0) * 1000)
        self.journal.enregistrer("wouri", request.url, response.status, len(response.body), duree)
        essai = request.meta.get("vigie_essai", 0)
        if response.status in STATUTS_REFUS:
            retry_after = response.headers.get("Retry-After")
            pause = delai_apres_refus(retry_after.decode() if retry_after else None, essai)
        elif response.status in STATUTS_TEMPORAIRES:
            pause = delai_apres_refus(None, essai)
        else:
            return response
        log.warning("%s : statut %s, pause de %.1f s (essai %d)", request.url, response.status, pause, essai + 1)
        return self._reessayer(request, pause) or response     # essais épuisés : l'araignée verra le statut d'erreur

    def process_exception(self, request, exception, spider=None):
        if isinstance(exception, IgnoreRequest):
            return None
        duree = int(request.meta.get("download_latency", 0) * 1000)
        self.journal.enregistrer("wouri", request.url, 0, 0, duree)       # statut 0 : pas de réponse
        return self._reessayer(request, delai_apres_refus(None, request.meta.get("vigie_essai", 0)))
