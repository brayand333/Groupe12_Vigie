"""Politique de collecte, indépendante du transport : robots.txt, rythme, pauses imposées par le serveur.

Le même objet sert le client asynchrone, le client synchrone et (mission 2) le middleware Scrapy :
une seule règle pour tous les composants de la Vigie. L'état est protégé par un verrou.
"""
import threading, time
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.robotparser import RobotFileParser

ATTENTE_MIN_SANS_RETRY_AFTER = 5.0     # exigence du sujet : au moins 5 s après un 429/503 sans Retry-After
ATTENTE_MAX = 600.0


class Interdit(Exception):
    """L'adresse est interdite par le robots.txt : aucune requête n'est envoyée."""


class ErreurRobots(Exception):
    """robots.txt inaccessible (5xx) : par prudence, on ne collecte rien."""


class TropDeRequetes(Exception):
    """Le serveur a répondu 429/503 à chaque essai."""


@dataclass(frozen=True)
class RegleSource:
    nom: str
    base_url: str
    user_agent: str
    delai_min: float = 1.0
    max_simultanees: int = 1
    respecter_robots: bool = True


def delai_apres_refus(retry_after, essai, maintenant=None):
    """Durée d'attente après un 429/503. `retry_after` : valeur brute de l'en-tête, ou None.

    Retry-After en secondes ou en date HTTP, respecté tel quel (plafond de sécurité 600 s).
    Sans en-tête (ou illisible) : 5 s, doublées à chaque essai.
    """
    if retry_after:
        v = retry_after.strip()
        try:
            return min(max(float(v), 0.0), ATTENTE_MAX)
        except ValueError:
            try:
                d = parsedate_to_datetime(v)
                if d.tzinfo is None:
                    d = d.replace(tzinfo=timezone.utc)
                now = maintenant or datetime.now(timezone.utc)
                return min(max((d - now).total_seconds(), 0.0), ATTENTE_MAX)
            except (TypeError, ValueError):
                pass
    return min(ATTENTE_MIN_SANS_RETRY_AFTER * (2 ** essai), ATTENTE_MAX)


class Politesse:
    def __init__(self, regle, horloge=time.monotonic):
        self.regle, self._horloge = regle, horloge
        self._verrou = threading.Lock()
        self._prochain = 0.0          # plus tôt possible pour la prochaine requête
        self._dernier = None          # instant d'envoi de la dernière requête réservée
        self._robots = None
        self._crawl_delay = None
        self.refuses = []             # adresses refusées (preuve pour les tests et le rapport)
        self.pauses_imposees = 0      # compteur : permet à une requête déjà en attente de voir qu'un 429 est arrivé

    # --- robots.txt ---------------------------------------------------------
    @property
    def robots_charge(self):
        return self._robots is not None or not self.regle.respecter_robots

    def charger_robots(self, statut, texte=""):
        rp = RobotFileParser()
        if statut >= 500:
            raise ErreurRobots(f"robots.txt a répondu {statut} : collecte suspendue")
        if statut in (401, 403):
            rp.disallow_all = True
        elif statut >= 400:
            rp.allow_all = True
        else:
            rp.parse(texte.splitlines())
        self._robots = rp
        cd = rp.crawl_delay(self.regle.user_agent)
        self._crawl_delay = float(cd) if cd is not None else None
        with self._verrou:   # le Crawl-delay n'est connu qu'ici : il s'applique déjà à la requête qui suit robots.txt
            if self._dernier is not None:
                self._prochain = max(self._prochain, self._dernier + self.delai_effectif)

    def autorise(self, url):
        if not self.regle.respecter_robots:
            return True
        if self._robots is None:
            raise RuntimeError("robots.txt non chargé")
        ok = self._robots.can_fetch(self.regle.user_agent, url)
        if not ok:
            self.refuses.append(url)
        return ok

    @property
    def delai_effectif(self):
        return max(self.regle.delai_min, self._crawl_delay or 0.0)

    # --- rythme -------------------------------------------------------------
    def reserver(self):
        """Réserve le prochain créneau et renvoie le temps à attendre avant d'envoyer (sans dormir)."""
        with self._verrou:
            now = self._horloge()
            debut = max(now, self._prochain)
            self._prochain = debut + self.delai_effectif
            self._dernier = debut
            return debut - now

    def imposer_pause(self, secondes):
        """Après un 429/503 : plus aucune requête de cette source avant `secondes`."""
        with self._verrou:
            self._prochain = max(self._prochain, self._horloge() + secondes)
            self.pauses_imposees += 1
