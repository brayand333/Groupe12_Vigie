"""Journalise chaque requête dans la table requetes et respecte Retry-After (429/503)."""
import sqlite3
import time
from datetime import datetime

from vigie.collecte import DB_PATH, DELAI_DEFAUT, init_db

ESSAIS_MAX = 3
SOURCE = "wouri"


class JournalEtRetryAfter:
    def __init__(self, crawler):
        self.crawler = crawler
        init_db(DB_PATH)

    @classmethod
    def from_crawler(cls, crawler):
        return cls(crawler)

    def _journaliser(self, request, response):
        duree_ms = int(request.meta.get("download_latency", 0) * 1000)
        with sqlite3.connect(DB_PATH) as db:
            db.execute(
                "INSERT INTO requetes (source, url, statut, octets, duree_ms, date) "
                "VALUES (?,?,?,?,?,?)",
                (SOURCE, response.url, response.status, len(response.body), duree_ms,
                 datetime.now().isoformat(timespec="seconds")),
            )

    @staticmethod
    def _attente(response):
        valeur = response.headers.get("Retry-After")
        try:
            return max(float(valeur.decode()), 0.0) if valeur else DELAI_DEFAUT
        except ValueError:
            return DELAI_DEFAUT

    def process_response(self, request, response):
        self._journaliser(request, response)
        if response.status in (429, 503):
            essais = request.meta.get("essais_retry_after", 0)
            if essais < ESSAIS_MAX:
                attente = self._attente(response)
                self.crawler.spider.logger.warning(
                    "HTTP %s sur %s : pause de %.1f s", response.status, response.url, attente)
                # Une seule requête à la fois : suspendre ici suspend toute la collecte,
                # ce qui retarde bien la requête suivante du délai demandé.
                time.sleep(attente)
                nouvelle = request.replace(dont_filter=True)
                nouvelle.meta["essais_retry_after"] = essais + 1
                return nouvelle
        return response