"""Module de collecte responsable : tous les composants de la Vigie passent par ici."""
import os
import sqlite3
import threading
import time
from datetime import datetime
from urllib.robotparser import RobotFileParser

import requests
from dotenv import load_dotenv

load_dotenv()

BASE_URL = os.getenv("WOURI_URL", "http://127.0.0.1:8000")
CODE_GROUPE = os.getenv("CODE_GROUPE", "G03")
COURRIEL = os.getenv("COURRIEL", "prenom.nom@exemple.com")
USER_AGENT = f"VigieWouri/1.0 (+{CODE_GROUPE}; {COURRIEL})"
DB_PATH = os.getenv("DB_PATH", "data/vigie.sqlite")
DELAI_DEFAUT = 5  # secondes, si 429/503 sans Retry-After
ESSAIS_MAX = 4


class InterditParRobots(Exception):
    """L'adresse demandée est interdite par le robots.txt."""


def init_db(chemin=DB_PATH):
    os.makedirs(os.path.dirname(chemin) or ".", exist_ok=True)
    with sqlite3.connect(chemin) as db:
        db.execute(
            """CREATE TABLE IF NOT EXISTS requetes (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                source TEXT, url TEXT, statut INTEGER,
                octets INTEGER, duree_ms INTEGER, date TEXT)"""
        )


def lire_retry_after(reponse):
    """Retry-After en secondes (nombre entier ou décimal), sinon None."""
    valeur = reponse.headers.get("Retry-After")
    try:
        return max(float(valeur), 0.0) if valeur else None
    except ValueError:  # format date HTTP : non géré, on retombera sur le délai par défaut
        return None


class ClientPoli:
    def __init__(self, source, base_url, user_agent, max_simultanees=3,
                 db_path=DB_PATH, horloge=time.monotonic, pause=time.sleep):
        self.source = source
        self.base_url = base_url.rstrip("/")
        self.user_agent = user_agent
        self.db_path = db_path
        self._horloge = horloge
        self._pause = pause
        self._session = requests.Session()
        self._session.headers["User-Agent"] = user_agent
        self._places = threading.BoundedSemaphore(max_simultanees)
        self._verrou = threading.Lock()
        self._pas_avant = 0.0   # instant avant lequel aucune requête ne part
        self._delai = 0.0       # Crawl-delay
        self._robots = None

    # -- robots.txt -------------------------------------------------
    def _charger_robots(self):
        r = self._envoyer(self.base_url + "/robots.txt")
        rp = RobotFileParser()
        if r.status_code == 200:
            rp.parse(r.text.splitlines())
        elif r.status_code >= 500:
            raise RuntimeError(f"robots.txt indisponible ({r.status_code}) : on ne collecte pas")
        else:
            rp.parse([])  # 4xx : pas de robots.txt, tout est permis
        self._delai = float(rp.crawl_delay(self.user_agent) or 0)
        self._robots = rp

    # -- envoi d'une requête ----------------------------------------
    def _envoyer(self, url, en_tetes=None):
        with self._places:
            self.attendre_creneau()
            debut = self._horloge()
            r = self._session.get(url, headers=en_tetes, timeout=30)
            duree_ms = int((self._horloge() - debut) * 1000)
        self._journaliser(url, r.status_code, len(r.content), duree_ms)
        return r

    def attendre_creneau(self):
        """Bloque jusqu'à ce qu'une requête puisse partir (Crawl-delay, Retry-After)."""
        with self._verrou:
            attente = self._pas_avant - self._horloge()
            if attente > 0:
                self._pause(attente)
            self._pas_avant = self._horloge() + self._delai

    def autorise(self, url):
        """Vrai si le robots.txt autorise cette adresse."""
        if self._robots is None:
            self._charger_robots()
        return self._robots.can_fetch(self.user_agent, url)

    def journaliser(self, url, statut, octets, duree_ms):
        """Enregistre une requête dans la table requetes (aussi pour le navigateur)."""
        self._journaliser(url, statut, octets, duree_ms)

    def _journaliser(self, url, statut, octets, duree_ms):
        with sqlite3.connect(self.db_path) as db:
            db.execute(
                "INSERT INTO requetes (source, url, statut, octets, duree_ms, date) VALUES (?,?,?,?,?,?)",
                (self.source, url, statut, octets, duree_ms,
                 datetime.now().isoformat(timespec="seconds")),
            )

    # -- interface publique -----------------------------------------
    def ajouter_cookies(self, cookies):
        """Reprend les cookies d'une session ouverte dans le navigateur (liste Playwright)."""
        for c in cookies:
            self._session.cookies.set(c["name"], c["value"],
                                      domain=c.get("domain", ""), path=c.get("path", "/"))
    def crawl_delay(self):
        """Crawl-delay du robots.txt (secondes), chargé au besoin."""
        if self._robots is None:
            self._charger_robots()
        return self._delai

    def get(self, url, en_tetes=None):
        if self._robots is None:
            self._charger_robots()
        if not self._robots.can_fetch(self.user_agent, url):
            raise InterditParRobots(url)
        for _ in range(ESSAIS_MAX):
            r = self._envoyer(url, en_tetes)
            if r.status_code not in (429, 503):
                return r
            attente = lire_retry_after(r)
            if attente is None:
                attente = DELAI_DEFAUT
            with self._verrou:  # retarde aussi les requêtes suivantes
                self._pas_avant = max(self._pas_avant, self._horloge() + attente)
        return r