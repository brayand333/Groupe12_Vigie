
"""Collecte des images Wouri et Wikimedia Commons."""

import asyncio
import html
import json
import re
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

from vigie.commun import ClientAsync
from vigie.images.telechargement import TelechargeurImages


# ============================================================
# 1. TÉLÉCHARGEMENT DES IMAGES WOURI
# ============================================================

async def telecharger_photos(
    base,
    regle,
    journal,
    annonces=None,
    dossier="data/images",
):
    """Télécharge les photos référencées dans SQLite."""

    # L'ETag connu est dans images_telechargees (la table photos ne garde que annonce, url, largeur, origine
    # depuis la migration de base.py) : le lire dans photos faisait planter la requête (« no such column: etag »).
    sql = """
        SELECT p.annonce, p.url, i.etag
        FROM photos p
        LEFT JOIN images_telechargees i ON i.annonce = p.annonce AND i.url = p.url
        WHERE p.origine IN ('fiche', 'galerie', 'liste', 'json-ld', 'telechargement')
    """

    parametres = ()

    if annonces:
        marques = ",".join("?" for _ in annonces)
        sql += f" AND p.annonce IN ({marques})"
        parametres = tuple(annonces)

    curseur = base.c.execute(sql, parametres)
    colonnes = [description[0] for description in curseur.description]
    lignes = [
        dict(zip(colonnes, ligne))
        for ligne in curseur.fetchall()
    ]

    statistiques = {
        "images_a_traiter": len(lignes),
        "telechargees": 0,
        "non_modifiees": 0,
        "rejetees": 0,
        "erreurs": 0,
        "jetons_image": 0,
        "photos_avec_gps": 0,
    }

    verrou = asyncio.Lock()

    async with TelechargeurImages(regle, journal, dossier) as telechargeur:
        semaphore = asyncio.Semaphore(regle.max_simultanees)

        async def traiter(ligne):
            async with semaphore:
                try:
                    resultat = await telechargeur.telecharger(
                        ligne["url"],
                        etag=ligne["etag"],
                    )

                    if resultat.statut in ("telecharge", "non_modifie"):
                        base.enregistrer_resultat_image(
                            ligne["annonce"], resultat
                        )

                    if resultat.jeton:
                        # Jeton de contrôle caché dans l'EXIF de l'image : vérifié à la soutenance.
                        with base.c:
                            base.c.execute(
                                "INSERT OR REPLACE INTO controles(chemin, jeton, jour, source) "
                                "VALUES (?, ?, ?, 'image')",
                                (urlsplit(ligne["url"]).path, resultat.jeton, date.today().isoformat()),
                            )

                    async with verrou:
                        if resultat.jeton:
                            statistiques["jetons_image"] += 1
                        if resultat.latitude is not None:
                            statistiques["photos_avec_gps"] += 1
                        if resultat.statut == "telecharge":
                            statistiques["telechargees"] += 1
                        elif resultat.statut == "non_modifie":
                            statistiques["non_modifiees"] += 1
                        elif resultat.statut == "rejete":
                            statistiques["rejetees"] += 1
                        else:
                            statistiques["erreurs"] += 1

                    print(f'{ligne["annonce"]} : {resultat.statut}')

                except Exception as exc:
                    async with verrou:
                        statistiques["erreurs"] += 1
                    print(f'Erreur image {ligne["url"]} : {exc}')

        await asyncio.gather(*(traiter(ligne) for ligne in lignes))

    return statistiques


# ============================================================
# 2. OUTILS WIKIMEDIA COMMONS
# ============================================================

URL_API_COMMONS = "https://commons.wikimedia.org/w/api.php"

CATEGORIES_COMMONS = [
    "Category:Douala",
    "Category:Yaoundé",
    "Category:Bafoussam",
]


def nettoyer_texte(valeur):
    """Retire les balises HTML des métadonnées Commons."""

    if not valeur:
        return ""

    valeur = re.sub(r"<[^>]+>", " ", str(valeur))
    return html.unescape(valeur).strip()


def valeur_metadata(metadonnees, champ):
    """Récupère proprement une valeur extmetadata."""

    donnee = metadonnees.get(champ, {})
    if isinstance(donnee, dict):
        return nettoyer_texte(donnee.get("value", ""))
    return nettoyer_texte(donnee)


def licence_autorisee(metadonnees):
    """
    Accepte seulement :
    - domaine public ;
    - CC0 ;
    - CC BY ;
    - CC BY-SA.

    Refuse notamment CC BY-NC et CC BY-ND.
    """

    licence = valeur_metadata(
        metadonnees, "LicenseShortName"
    ).lower()

    licence = licence.replace("-", " ").replace("_", " ")
    licence = re.sub(r"\s+", " ", licence).strip()

    if "public domain" in licence:
        return True

    if re.search(r"\bcc0\b", licence):
        return True

    if re.match(r"^cc by sa(?:\s+\d|$)", licence):
        return True

    if re.match(r"^cc by(?:\s+\d|$)", licence):
        return True

    return False


def extraire_attribution(page, information):
    """Construit les informations nécessaires à l'attribution."""

    meta = information.get("extmetadata", {})

    return {
        "titre": page.get("title", ""),
        "auteur": valeur_metadata(meta, "Artist"),
        "licence": valeur_metadata(meta, "LicenseShortName"),
        "url_licence": valeur_metadata(meta, "LicenseUrl"),
        "description": valeur_metadata(meta, "ImageDescription"),
        "page_commons": information.get("descriptionurl", ""),
        "url_image": information.get("thumburl", ""),
        "largeur_miniature": information.get("thumbwidth"),
        "hauteur_miniature": information.get("thumbheight"),
    }


# ============================================================
# 3. TABLE SQLITE DES IMAGES COMMONS
# ============================================================

def preparer_table_commons(base):
    """Crée la table de conservation des images Commons."""

    base.c.execute(
        """
        CREATE TABLE IF NOT EXISTS commons_images (
            page_commons TEXT PRIMARY KEY,
            titre TEXT NOT NULL,
            auteur TEXT,
            licence TEXT,
            url_licence TEXT,
            description TEXT,
            categorie TEXT,
            url_image TEXT,
            chemin_local TEXT,
            sha256 TEXT,
            taille INTEGER,
            largeur INTEGER,
            hauteur INTEGER,
            date_collecte TEXT DEFAULT CURRENT_TIMESTAMP,
            credit TEXT
        )
        """
    )
    colonnes = {ligne[1] for ligne in base.c.execute("PRAGMA table_info(commons_images)")}
    if "credit" not in colonnes:                     # base créée avant l'ajout de la mention de crédit
        base.c.execute("ALTER TABLE commons_images ADD COLUMN credit TEXT")
    base.c.commit()


def mention_credit(attribution):
    """Mention de crédit exigée par la licence : titre, auteur, licence (et son lien), page de description."""
    titre = (attribution.get("titre") or "").removeprefix("File:").rsplit(".", 1)[0]
    auteur = attribution.get("auteur") or "auteur inconnu"
    licence = attribution.get("licence") or "licence inconnue"
    if attribution.get("url_licence"):
        licence = f"{licence} ({attribution['url_licence']})"
    return f"« {titre} », {auteur}, {licence}, via Wikimedia Commons : {attribution.get('page_commons')}"


def enregistrer_commons(base, attribution, resultat):
    """Enregistre l'image téléchargée et ses crédits dans SQLite."""

    page_commons = (
        attribution.get("page_commons")
        or attribution.get("titre")
    )

    base.c.execute(
        """
        INSERT OR REPLACE INTO commons_images (
            page_commons,
            titre,
            auteur,
            licence,
            url_licence,
            description,
            categorie,
            url_image,
            chemin_local,
            sha256,
            taille,
            largeur,
            hauteur,
            date_collecte,
            credit
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP, ?)
        """,
        (
            page_commons,
            attribution.get("titre", ""),
            attribution.get("auteur", ""),
            attribution.get("licence", ""),
            attribution.get("url_licence", ""),
            attribution.get("description", ""),
            attribution.get("categorie", ""),
            attribution.get("url_image", ""),
            str(resultat.chemin),
            resultat.sha256,
            resultat.taille,
            attribution.get("largeur_miniature"),
            attribution.get("hauteur_miniature"),
            mention_credit(attribution),
        ),
    )

    base.c.commit()


# ============================================================
# 4. RECHERCHE ET TÉLÉCHARGEMENT COMMONS
# ============================================================

async def telecharger_commons(
    regle,
    journal,
    base,
    dossier="data/images/commons",
    dossier_attributions="data/commons",
    limite_par_categorie=100,
):
    """
    Recherche et télécharge les images des trois villes.

    - Pagination MediaWiki.
    - Miniatures de 800 pixels maximum.
    - Licences autorisées uniquement.
    - Trois téléchargements simultanés maximum.
    - Crédits enregistrés dans SQLite et dans un fichier JSONL.
    """

    Path(dossier).mkdir(parents=True, exist_ok=True)
    Path(dossier_attributions).mkdir(parents=True, exist_ok=True)

    fichier_attributions = (
        Path(dossier_attributions) / "attributions.jsonl"
    )

    preparer_table_commons(base)

    statistiques = {
        "categories": len(CATEGORIES_COMMONS),
        "images_trouvees": 0,
        "licences_acceptees": 0,
        "telechargees": 0,
        "non_modifiees": 0,
        "licences_refusees": 0,
        "erreurs": 0,
    }

    images_a_telecharger = []
    urls_vues = set()

    # Recherche paginée des images dans les catégories.
    async with ClientAsync(regle, journal) as client:

        for categorie in CATEGORIES_COMMONS:
            print(f"\nRecherche Commons : {categorie}")

            continuation = {}
            nombre_categorie = 0

            while nombre_categorie < limite_par_categorie:
                parametres = {
                    "action": "query",
                    "format": "json",
                    "generator": "categorymembers",
                    "gcmtitle": categorie,
                    "gcmtype": "file",
                    "gcmlimit": "50",
                    "prop": "imageinfo",
                    "iiprop": "url|extmetadata",
                    "iiurlwidth": "800",
                }

                parametres.update(continuation)

                reponse = await client.get(
                    URL_API_COMMONS,
                    params=parametres,
                )
                reponse.raise_for_status()

                donnees = reponse.json()
                pages = (
                    donnees.get("query", {})
                    .get("pages", {})
                )

                for page in pages.values():
                    if nombre_categorie >= limite_par_categorie:
                        break

                    statistiques["images_trouvees"] += 1
                    nombre_categorie += 1

                    informations = page.get("imageinfo", [])
                    if not informations:
                        continue

                    information = informations[0]
                    metadonnees = information.get("extmetadata", {})

                    if not licence_autorisee(metadonnees):
                        statistiques["licences_refusees"] += 1
                        continue

                    attribution = extraire_attribution(
                        page, information
                    )

                    url_miniature = attribution["url_image"]

                    if not url_miniature:
                        statistiques["erreurs"] += 1
                        continue

                    largeur = attribution["largeur_miniature"]
                    if largeur and int(largeur) > 800:
                        statistiques["erreurs"] += 1
                        continue

                    if url_miniature in urls_vues:
                        continue

                    urls_vues.add(url_miniature)
                    attribution["categorie"] = categorie
                    images_a_telecharger.append(attribution)
                    statistiques["licences_acceptees"] += 1

                continuation = donnees.get("continue", {})
                if not continuation:
                    break

            print(
                f"Images examinées dans {categorie} : "
                f"{nombre_categorie}"
            )

    # Téléchargement des miniatures et sauvegarde des crédits.
    verrou = asyncio.Lock()

    async with TelechargeurImages(
        regle,
        journal,
        dossier=dossier,
        taille_max=15 * 1024 * 1024,
    ) as telechargeur:

        semaphore = asyncio.Semaphore(3)

        async def telecharger_une_image(attribution):
            async with semaphore:
                try:
                    resultat = await telechargeur.telecharger(
                        attribution["url_image"],
                        etag=None,
                    )

                    if resultat.statut == "telecharge":
                        attribution["chemin_local"] = str(
                            resultat.chemin
                        )
                        attribution["sha256"] = resultat.sha256
                        attribution["taille"] = resultat.taille

                        async with verrou:
                            enregistrer_commons(
                                base, attribution, resultat
                            )

                            with fichier_attributions.open(
                                "a", encoding="utf-8"
                            ) as fichier:
                                fichier.write(
                                    json.dumps(
                                        attribution,
                                        ensure_ascii=False,
                                    ) + "\n"
                                )

                            statistiques["telechargees"] += 1

                    elif resultat.statut == "non_modifie":
                        async with verrou:
                            statistiques["non_modifiees"] += 1

                    else:
                        async with verrou:
                            statistiques["erreurs"] += 1

                    print(
                        f'{attribution["titre"]} : '
                        f'{resultat.statut}'
                    )

                except Exception as exc:
                    async with verrou:
                        statistiques["erreurs"] += 1

                    print(
                        f'Erreur Commons {attribution["titre"]} : '
                        f'{exc}'
                    )

        await asyncio.gather(
            *(
                telecharger_une_image(image)
                for image in images_a_telecharger
            )
        )

    return statistiques
