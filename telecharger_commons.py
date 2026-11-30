
"""Lance le téléchargement des images Wikimedia Commons."""

import asyncio

from vigie.commun.config import charger
from vigie.commun.journal import Journal
from vigie.commun import regles
from vigie.annonces.base import Base
from vigie.images.collecte import telecharger_commons


async def main():
    cfg = charger()

    journal = Journal(cfg.base_donnees)
    base = Base(cfg.base_donnees)

    try:
        regle = regles(cfg)["commons"]

        resultats = await telecharger_commons(
            regle=regle,
            journal=journal,
            base=base,
            dossier="data/images/commons",
            dossier_attributions="data/commons",
            limite_par_categorie=100,
        )

        print("\n" + "=" * 55)
        print("BILAN WIKIMEDIA COMMONS")
        print("=" * 55)

        for nom, valeur in resultats.items():
            print(f"{nom} : {valeur}")

        total = base.c.execute(
            "SELECT COUNT(*) FROM commons_images"
        ).fetchone()[0]

        print("\nImages enregistrées dans SQLite :", total)

    finally:
        base.fermer()
        journal.connexion.close()


if __name__ == "__main__":
    asyncio.run(main())
