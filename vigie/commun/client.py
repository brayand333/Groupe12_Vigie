
"""Clients HTTP responsables (asynchrone et synchrone) : toute la Vigie passe par ici."""

import asyncio
import time
from urllib.parse import urljoin

import httpx2

from .politesse import (
    Politesse,
    Interdit,
    TropDeRequetes,
    delai_apres_refus,
)

STATUTS_REFUS = (429, 503)
STATUTS_TEMPORAIRES = (500, 502, 504)
ESSAIS = 4


def _absolue(regle, url):
    return url if url.startswith("http") else urljoin(
        regle.base_url + "/", url.lstrip("/")
    )


class ClientAsync:
    def __init__(
        self,
        regle,
        journal,
        transport=None,
        dormir=asyncio.sleep,
        horloge=time.monotonic,
        essais=ESSAIS,
        timeout=20.0,
    ):
        self.regle = regle
        self.journal = journal
        self._dormir = dormir
        self.essais = essais
        self.politesse = Politesse(regle, horloge)

        self._http = httpx2.AsyncClient(
            transport=transport,
            headers={"User-Agent": regle.user_agent},
            timeout=timeout,
            follow_redirects=False,
        )

        self._sem = None
        self._verrou_robots = None

    async def __aenter__(self):
        return self

    async def __aexit__(self, *a):
        await self._http.aclose()

    async def _envoyer(self, url, **kw):
        """Une requête réseau journalisée."""

        t0 = time.perf_counter()

        try:
            r = await self._http.get(url, **kw)
        except httpx2.TransportError:
            self.journal.enregistrer(
                self.regle.nom,
                url,
                0,
                0,
                int((time.perf_counter() - t0) * 1000),
            )
            return None

        self.journal.enregistrer(
            self.regle.nom,
            url,
            r.status_code,
            len(r.content),
            int((time.perf_counter() - t0) * 1000),
        )

        return r

    async def _assurer_robots(self):
        if self.politesse.robots_charge:
            return

        if self._verrou_robots is None:
            self._verrou_robots = asyncio.Lock()

        async with self._verrou_robots:
            if self.politesse.robots_charge:
                return

            await self._dormir(self.politesse.reserver())

            r = await self._envoyer(
                _absolue(self.regle, "/robots.txt")
            )

            self.politesse.charger_robots(
                r.status_code if r else 599,
                r.text if r else "",
            )

    async def get(self, url, **kw):
        url = _absolue(self.regle, url)

        await self._assurer_robots()

        if not self.politesse.autorise(url):
            raise Interdit(url)

        if self._sem is None:
            self._sem = asyncio.Semaphore(
                self.regle.max_simultanees
            )

        derniere = None

        for essai in range(self.essais):
            async with self._sem:
                while True:
                    vu = self.politesse.pauses_imposees

                    await self._dormir(
                        self.politesse.reserver()
                    )

                    if self.politesse.pauses_imposees == vu:
                        break

                r = await self._envoyer(url, **kw)

            if r is None or r.status_code in STATUTS_TEMPORAIRES:
                self.politesse.imposer_pause(
                    delai_apres_refus(None, essai)
                )
                derniere = r
                continue

            if r.status_code in STATUTS_REFUS:
                self.politesse.imposer_pause(
                    delai_apres_refus(
                        r.headers.get("Retry-After"),
                        essai,
                    )
                )
                derniere = r
                continue

            return r

        raise TropDeRequetes(
            f"{url} : {self.essais} essais sans réponse exploitable "
            f"(dernier statut "
            f"{derniere.status_code if derniere else 'réseau'})"
        )


class ClientSync:
    """Client synchrone utilisant la même politique de politesse."""

    def __init__(
        self,
        regle,
        journal,
        transport=None,
        dormir=time.sleep,
        horloge=time.monotonic,
        essais=ESSAIS,
        timeout=20.0,
        politesse=None,
    ):
        self.regle = regle
        self.journal = journal
        self._dormir = dormir
        self.essais = essais

        self.politesse = politesse or Politesse(
            regle,
            horloge,
        )

        self._http = httpx2.Client(
            transport=transport,
            headers={"User-Agent": regle.user_agent},
            timeout=timeout,
            follow_redirects=False,
        )

    def close(self):
        self._http.close()

    def _envoyer(self, url, **kw):
        """Envoie une requête et journalise sa réponse."""

        t0 = time.perf_counter()

        try:
            r = self._http.get(url, **kw)

        except httpx2.TransportError:
            self.journal.enregistrer(
                self.regle.nom,
                url,
                0,
                0,
                int((time.perf_counter() - t0) * 1000),
            )
            return None

        self.journal.enregistrer(
            self.regle.nom,
            url,
            r.status_code,
            len(r.content),
            int((time.perf_counter() - t0) * 1000),
        )

        # Correction : renvoyer la réponse HTTP au demandeur.
        return r

    def assurer_robots(self):
        """Charge robots.txt une seule fois."""

        if not self.politesse.robots_charge:
            self._dormir(
                self.politesse.reserver()
            )

            r = self._envoyer(
                _absolue(self.regle, "/robots.txt")
            )

            self.politesse.charger_robots(
                r.status_code if r else 599,
                r.text if r else "",
            )

    def get(self, url, **kw):
        url = _absolue(self.regle, url)

        self.assurer_robots()

        if not self.politesse.autorise(url):
            raise Interdit(url)

        derniere = None

        for essai in range(self.essais):
            self._dormir(
                self.politesse.reserver()
            )

            r = self._envoyer(url, **kw)

            if r is None or r.status_code in STATUTS_TEMPORAIRES:
                self.politesse.imposer_pause(
                    delai_apres_refus(None, essai)
                )
                derniere = r
                continue

            if r.status_code in STATUTS_REFUS:
                self.politesse.imposer_pause(
                    delai_apres_refus(
                        r.headers.get("Retry-After"),
                        essai,
                    )
                )
                derniere = r
                continue

            return r

        raise TropDeRequetes(
            f"{url} : {self.essais} essais sans réponse exploitable "
            f"(dernier statut "
            f"{derniere.status_code if derniere else 'réseau'})"
        )
