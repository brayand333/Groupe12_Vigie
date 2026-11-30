
import asyncio

from pathlib import Path

from vigie.commun.config import charger
from vigie.commun.journal import Journal
from vigie.commun import regles
from vigie.annonces.base import Base
from vigie.images.telechargement import TelechargeurImages


async def main():
    cfg = charger()
    journal = Journal(cfg.base_donnees)
    base = Base(cfg.base_donnees)

    try:
        ligne = base.c.execute(
            """
            SELECT annonce, url
            FROM photos
            WHERE url LIKE 'http%'
            LIMIT 1
            """
        ).fetchone()

        if ligne is None:
            print("Aucune URL d'image disponible.")
            return

        annonce, url = ligne

        print("Annonce :", annonce)
        print("URL :", url)
        print("\nTéléchargement réel en cours...")

        regle = regles(cfg)["wouri"]

        async with TelechargeurImages(
            regle,
            journal,
            dossier="data/images",
        ) as telechargeur:

            # Aucun ETag : on demande le contenu complet.
            resultat = await telechargeur.telecharger(
                url,
                etag=None,
            )

        print("\n========== RÉSULTAT ==========")
        print("Statut :", resultat.statut)
        print("Chemin :", resultat.chemin)
        print("Fichier présent :", Path(resultat.chemin).is_file())
        print("Taille :", resultat.taille, "octets")
        print("SHA-256 :", resultat.sha256)
        print("Hash perceptuel :", resultat.hash_perceptuel)
        print("ETag :", resultat.etag)
        print("Type MIME :", resultat.type_mime)
        print("Dimensions :", resultat.largeur, "x", resultat.hauteur)
        print("Appareil :", resultat.appareil)
        print("Date photo :", resultat.date_photo)
        print("Latitude :", resultat.latitude)
        print("Longitude :", resultat.longitude)
        print("Erreur :", resultat.erreur)

        if resultat.statut == "telecharge":
            base.enregistrer_resultat_image(annonce, resultat)
            print("\nImage téléchargée et enregistrée dans SQLite.")

        elif resultat.statut == "non_modifie":
            print("\nLe serveur a encore répondu sans retransmettre l'image.")

        else:
            print("\nLe téléchargement n'a pas abouti.")

    finally:
        base.fermer()
        journal.connexion.close()


if __name__ == "__main__":
    asyncio.run(main())
