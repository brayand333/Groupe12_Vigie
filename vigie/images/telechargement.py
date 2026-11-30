
"""Téléchargement asynchrone et sécurisé des images de la Vigie."""

import asyncio
import hashlib
import os
import re
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

import httpx2
import imagehash
from PIL import Image, UnidentifiedImageError

from vigie.commun.client import ClientAsync
from vigie.commun.politesse import (
    Interdit,
    TropDeRequetes,
    delai_apres_refus,
)


TAILLE_MAX = 15 * 1024 * 1024
TAILLE_BLOC = 64 * 1024

TYPES_IMAGE = {
    "image/jpeg",
    "image/png",
    "image/webp",
    "image/gif",
    "image/tiff",
    "image/bmp",
}

STATUTS_TEMPORAIRES = (500, 502, 504)
STATUTS_REFUS = (429, 503)


@dataclass
class ResultatImage:
    url: str
    chemin: str | None
    statut: str
    taille: int = 0
    sha256: str | None = None
    hash_perceptuel: str | None = None
    etag: str | None = None
    type_mime: str | None = None
    largeur: int | None = None
    hauteur: int | None = None
    appareil: str | None = None
    date_photo: str | None = None
    latitude: float | None = None
    longitude: float | None = None
    jeton: str | None = None
    erreur: str | None = None


def _fraction(valeur):
    """Convertit une valeur EXIF rationnelle en nombre."""
    try:
        return float(valeur)
    except (TypeError, ValueError, ZeroDivisionError):
        try:
            return (
                float(valeur.numerator)
                / float(valeur.denominator)
            )
        except (
            AttributeError,
            TypeError,
            ValueError,
            ZeroDivisionError,
        ):
            return None


def _coordonnees(gps, cle):
    """Convertit les coordonnées GPS EXIF en degrés décimaux."""
    valeurs = gps.get(cle)

    if not valeurs or len(valeurs) != 3:
        return None

    degres, minutes, secondes = (
        _fraction(v) for v in valeurs
    )

    if None in (degres, minutes, secondes):
        return None

    resultat = degres + minutes / 60 + secondes / 3600

    reference = gps.get(1 if cle == 2 else 3)

    if reference in ("S", "W"):
        resultat = -resultat

    return resultat


def lire_exif(chemin):
    """Extrait les métadonnées EXIF disponibles."""
    informations = {
        "appareil": None,
        "date_photo": None,
        "latitude": None,
        "longitude": None,
        "jeton": None,
    }

    try:
        with Image.open(chemin) as image:
            exif = image.getexif()

            # Le site cache le jeton de contrôle de chaque image dans ImageDescription : « controle=<16 hex> ».
            trouve = re.search(r"controle=([0-9a-f]{16})", str(exif.get(270) or ""))
            informations["jeton"] = trouve.group(1) if trouve else None

            informations["appareil"] = exif.get(272)
            informations["date_photo"] = (
                exif.get(36867) or exif.get(306)
            )

            gps = exif.get_ifd(34853)

            if gps:
                informations["latitude"] = _coordonnees(
                    gps, 2
                )
                informations["longitude"] = _coordonnees(
                    gps, 4
                )

    except (OSError, ValueError, TypeError):
        pass

    return informations


def analyser_image(chemin):
    """Vérifie l'image et calcule ses dimensions et son pHash."""
    with Image.open(chemin) as image:
        image.verify()

    with Image.open(chemin) as image:
        largeur, hauteur = image.size
        empreinte = str(
            imagehash.phash(image.convert("RGB"))
        )

    return largeur, hauteur, empreinte


class TelechargeurImages:
    """Téléchargeur asynchrone respectant les règles HTTP de la Vigie."""

    def __init__(
        self,
        regle,
        journal,
        dossier="data/images",
        taille_max=TAILLE_MAX,
        client=None,
    ):
        self.regle = regle
        self.journal = journal
        self.dossier = Path(dossier)
        self.taille_max = taille_max
        self.client = client
        self._possede_client = client is None

        self.dossier.mkdir(parents=True, exist_ok=True)

    async def __aenter__(self):
        if self.client is None:
            self.client = ClientAsync(
                self.regle,
                self.journal,
            )
        return self

    async def __aexit__(self, exc_type, exc, tb):
        if self._possede_client and self.client is not None:
            await self.client.__aexit__(
                exc_type, exc, tb
            )

    def _chemin_destination(self, url):
        """Construit un nom de fichier stable à partir de l'URL."""
        nom = hashlib.sha256(
            url.encode("utf-8")
        ).hexdigest()

        return self.dossier / f"{nom}.image"

    async def telecharger(self, url, etag=None):
        """Télécharge une image avec reprise conditionnelle ETag."""
        if self.client is None:
            raise RuntimeError(
                "Utilise TelechargeurImages avec 'async with'."
            )

        destination = self._chemin_destination(url)

        entetes = {}
        if etag:
            entetes["If-None-Match"] = etag

        from urllib.parse import urljoin

        url_complete = (
            url if url.startswith("http")
            else urljoin(
                self.regle.base_url.rstrip("/") + "/",
                url.lstrip("/"),
            )
        )

        await self.client._assurer_robots()

        if not self.client.politesse.autorise(url_complete):
            raise Interdit(url_complete)

        if self.client._sem is None:
            self.client._sem = asyncio.Semaphore(
                self.regle.max_simultanees
            )

        derniere = None

        for essai in range(self.client.essais):
            async with self.client._sem:
                while True:
                    vu = self.client.politesse.pauses_imposees

                    await self.client._dormir(
                        self.client.politesse.reserver()
                    )

                    if (
                        self.client.politesse.pauses_imposees
                        == vu
                    ):
                        break

                resultat = await self._telecharger_une_fois(
                    url_complete,
                    destination,
                    entetes,
                )

            if resultat.statut in (
                "telecharge",
                "non_modifie",
            ):
                return resultat

            if resultat.statut == "refuse":
                self.client.politesse.imposer_pause(
                    delai_apres_refus(
                        resultat.erreur,
                        essai,
                    )
                )
                derniere = resultat.erreur
                continue

            if resultat.statut == "erreur_temporaire":
                self.client.politesse.imposer_pause(
                    delai_apres_refus(None, essai)
                )
                derniere = resultat.erreur
                continue

            return resultat

        raise TropDeRequetes(
            f"{url_complete} : {self.client.essais} essais "
            f"sans réponse exploitable. Dernière erreur : {derniere}"
        )

    async def _telecharger_une_fois(
        self,
        url,
        destination,
        entetes,
    ):
        """Télécharge un flux HTTP dans un fichier temporaire."""
        debut = time.perf_counter()
        octets = 0
        statut_http = 0
        temporaire = None

        try:
            async with self.client._http.stream(
                "GET",
                url,
                headers=entetes,
            ) as reponse:

                statut_http = reponse.status_code
                etag = reponse.headers.get("ETag")

                if statut_http == 304:
                    return ResultatImage(
                        url=url,
                        chemin=(
                            str(destination)
                            if destination.exists()
                            else None
                        ),
                        statut="non_modifie",
                        etag=etag,
                    )

                if statut_http in STATUTS_REFUS:
                    return ResultatImage(
                        url=url,
                        chemin=None,
                        statut="refuse",
                        erreur=reponse.headers.get(
                            "Retry-After"
                        ),
                    )

                if statut_http in STATUTS_TEMPORAIRES:
                    return ResultatImage(
                        url=url,
                        chemin=None,
                        statut="erreur_temporaire",
                        erreur=f"HTTP {statut_http}",
                    )

                if statut_http != 200:
                    return ResultatImage(
                        url=url,
                        chemin=None,
                        statut="erreur",
                        erreur=f"HTTP {statut_http}",
                    )

                type_mime = (
                    reponse.headers.get(
                        "Content-Type", ""
                    )
                    .split(";")[0]
                    .strip()
                    .lower()
                )

                if type_mime not in TYPES_IMAGE:
                    return ResultatImage(
                        url=url,
                        chemin=None,
                        statut="rejete",
                        erreur=(
                            "Type de contenu interdit : "
                            + type_mime
                        ),
                    )

                longueur = reponse.headers.get(
                    "Content-Length"
                )

                if longueur:
                    try:
                        if int(longueur) > self.taille_max:
                            return ResultatImage(
                                url=url,
                                chemin=None,
                                statut="rejete",
                                erreur="Image trop volumineuse",
                            )
                    except ValueError:
                        pass

                fd, temporaire = tempfile.mkstemp(
                    suffix=".part",
                    dir=self.dossier,
                )
                os.close(fd)

                empreinte = hashlib.sha256()

                with open(temporaire, "wb") as fichier:
                    async for bloc in reponse.aiter_bytes(
                        chunk_size=TAILLE_BLOC
                    ):
                        octets += len(bloc)

                        if octets > self.taille_max:
                            raise ValueError(
                                "La taille réelle dépasse "
                                "la limite autorisée"
                            )

                        fichier.write(bloc)
                        empreinte.update(bloc)

            largeur, hauteur, phash = analyser_image(
                temporaire
            )

            exif = lire_exif(temporaire)

            os.replace(temporaire, destination)
            temporaire = None

            return ResultatImage(
                url=url,
                chemin=str(destination),
                statut="telecharge",
                taille=octets,
                sha256=empreinte.hexdigest(),
                hash_perceptuel=phash,
                etag=etag,
                type_mime=type_mime,
                largeur=largeur,
                hauteur=hauteur,
                appareil=exif["appareil"],
                date_photo=exif["date_photo"],
                latitude=exif["latitude"],
                longitude=exif["longitude"],
                jeton=exif["jeton"],
            )

        except (
            httpx2.TransportError,
            httpx2.TimeoutException,
        ) as exc:
            return ResultatImage(
                url=url,
                chemin=None,
                statut="erreur_temporaire",
                erreur=str(exc),
            )

        except (
            ValueError,
            OSError,
            UnidentifiedImageError,
        ) as exc:
            return ResultatImage(
                url=url,
                chemin=None,
                statut="rejete",
                erreur=str(exc),
            )

        finally:
            if temporaire and os.path.exists(temporaire):
                os.remove(temporaire)

            self.journal.enregistrer(
                self.regle.nom,
                url,
                statut_http,
                octets,
                int(
                    (time.perf_counter() - debut) * 1000
                ),
            )


async def telecharger_image(
    url,
    regle,
    journal,
    dossier="data/images",
    etag=None,
):
    """Fonction pratique de téléchargement d'une image."""
    async with TelechargeurImages(
        regle,
        journal,
        dossier,
    ) as telechargeur:
        return await telechargeur.telecharger(
            url,
            etag,
        )
