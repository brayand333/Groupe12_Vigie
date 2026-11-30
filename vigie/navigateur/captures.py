
"""Captures des fiches d'annonces avec Playwright."""

import hashlib
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urljoin, urlsplit, urlunsplit

from playwright.sync_api import sync_playwright


DOSSIER_CAPTURES = Path("data/captures")
LARGEUR_FENETRE = 1366
HAUTEUR_FENETRE = 900
FACTEUR_ECHELLE = 1


def attendre_galerie(page):
    """Déclenche les chargements différés et attend la stabilisation des images."""

    bloc = page.locator("article.annonce")
    bloc.wait_for(state="visible", timeout=30000)

    nombre_precedent = -1
    stabilite = 0

    for _ in range(40):
        nombre_actuel = bloc.locator("img").count()

        if nombre_actuel == nombre_precedent:
            stabilite += 1
        else:
            stabilite = 0

        if stabilite >= 3:
            break

        nombre_precedent = nombre_actuel
        page.mouse.wheel(0, 850)
        page.wait_for_timeout(400)

    images = bloc.locator("img")

    for index in range(images.count()):
        image = images.nth(index)
        image.scroll_into_view_if_needed()
        image.evaluate("(img) => img.decode().catch(() => {})")

    page.wait_for_load_state("networkidle", timeout=30000)
    page.wait_for_timeout(500)

    return bloc


def extraire_images(page, url):
    """Extrait les images de la fiche en privilégiant la meilleure résolution."""

    images = page.locator("article.annonce img")
    resultat = []

    for index in range(images.count()):
        image = images.nth(index)

        donnees = image.evaluate("""
            img => ({
                src: img.getAttribute("src"),
                srcset: img.getAttribute("srcset"),
                largeur_reelle: img.naturalWidth,
                alt: img.alt
            })
        """)

        candidats = []

        if donnees["srcset"]:
            for candidat in donnees["srcset"].split(","):
                morceaux = candidat.strip().split()

                if not morceaux:
                    continue

                largeur = 0
                if len(morceaux) > 1 and morceaux[1].endswith("w"):
                    largeur = int(morceaux[1][:-1])

                candidats.append((largeur, morceaux[0]))

        if candidats:
            largeur, chemin = max(candidats, key=lambda item: item[0])
        else:
            largeur = donnees["largeur_reelle"]
            chemin = donnees["src"]

        if not chemin:
            continue

        resultat.append({
            "url": urljoin(url, chemin),
            "largeur": largeur,
            "alt": donnees["alt"],
        })

    # Une même URL ne doit apparaître qu'une seule fois.
    uniques = {}
    for image in resultat:
        uniques[image["url"]] = image

    return list(uniques.values())


def cle_image(url):
    """Reconnaît les variantes 400, 800 et 1200 d'une même photo."""

    morceaux = urlsplit(url)
    chemin = re.sub(
        r"-(400|800|1200)(?=\.[^.]+$)",
        "-TAILLE",
        morceaux.path,
    )
    return urlunsplit((
        morceaux.scheme,
        morceaux.netloc,
        chemin,
        morceaux.query,
        morceaux.fragment,
    ))


def enregistrer_photos(base, annonce_id, images):
    """Complète la table photos sans écraser les origines déjà connues."""

    existantes = base.c.execute(
        "SELECT url FROM photos WHERE annonce = ?",
        (annonce_id,),
    ).fetchall()

    cles_existantes = {cle_image(ligne[0]) for ligne in existantes}

    with base.c:
        for image in images:
            url = image["url"]

            # Si la photo existe déjà sous une autre résolution,
            # on ne crée pas une deuxième ligne pour la même photo.
            if cle_image(url) in cles_existantes:
                continue

            base.c.execute(
                """
                INSERT INTO photos (annonce, url, largeur, origine)
                VALUES (?, ?, ?, 'galerie')
                ON CONFLICT(annonce, url) DO UPDATE SET
                    largeur = excluded.largeur
                """,
                (annonce_id, url, image["largeur"]),
            )

            cles_existantes.add(cle_image(url))


def capturer_annonce(
    url: str,
    annonce_id: str,
    base,
    largeur: int = LARGEUR_FENETRE,
    hauteur: int = HAUTEUR_FENETRE,
) -> Path:
    """Charge une annonce, complète ses photos et capture son bloc."""

    DOSSIER_CAPTURES.mkdir(parents=True, exist_ok=True)
    chemin = DOSSIER_CAPTURES / f"{annonce_id}.png"

    with sync_playwright() as playwright:
        navigateur = playwright.chromium.launch(headless=True)

        page = navigateur.new_page(
            viewport={"width": largeur, "height": hauteur},
            device_scale_factor=FACTEUR_ECHELLE,
        )

        try:
            page.goto(url, wait_until="networkidle", timeout=60000)

            bloc = attendre_galerie(page)
            images = extraire_images(page, url)

            enregistrer_photos(base, annonce_id, images)

            # La capture porte sur le bloc de l'annonce, pas toute la page.
            bloc.screenshot(path=str(chemin.resolve()))

            empreinte = hashlib.sha256(chemin.read_bytes()).hexdigest()

            with base.c:
                base.c.execute(
                    """
                    INSERT INTO captures
                        (annonce, chemin, sha256, date, url, navigateur)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(annonce, chemin) DO UPDATE SET
                        sha256 = excluded.sha256,
                        date = excluded.date,
                        url = excluded.url,
                        navigateur = excluded.navigateur
                    """,
                    (
                        annonce_id,
                        str(chemin),
                        empreinte,
                        datetime.now(timezone.utc).isoformat(),
                        url,
                        "Playwright Chromium",
                    ),
                )

            return chemin.resolve()

        finally:
            navigateur.close()
