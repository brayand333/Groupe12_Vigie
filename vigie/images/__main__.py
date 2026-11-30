"""Mission 4 : python -m vigie.images [--commons] [--annonces A0001 A0002]

Télécharge les photos des annonces (table photos, Mission 2 et 3) : flux par blocs, If-None-Match, type et
taille vérifiés, SHA-256, empreinte perceptuelle, EXIF (appareil, date, GPS) et jeton de contrôle de l'image.
--commons : interroge aussi Wikimedia Commons (Douala, Yaoundé, Bafoussam) ; le User-Agent contient alors
l'adresse de contact du .env, exigée par la politique Wikimedia.
"""
import argparse
import asyncio

from vigie.annonces.base import Base
from vigie.commun import Journal, charger, regles

from .collecte import telecharger_commons, telecharger_photos


async def principal(annonces=None, commons=False):
    cfg = charger()
    r = regles(cfg)
    journal = Journal(cfg.base_donnees)
    base = Base(cfg.base_donnees)
    try:
        print("=== Photos des annonces Wouri")
        print(await telecharger_photos(base, r["wouri"], journal, annonces=annonces, dossier="data/images"))
        if commons:
            print("=== Wikimedia Commons")
            print(await telecharger_commons(r["commons"], journal, base))
        print(f"requêtes journalisées : wouri {journal.compter('wouri')}, commons {journal.compter('commons')}, "
              f"dont 304 : {journal.compter(statut=304)}, dont 429 : {journal.compter(statut=429)}")
    finally:
        base.fermer()
        journal.connexion.close()


def main():
    p = argparse.ArgumentParser(description="Mission 4 : téléchargement des images")
    p.add_argument("--annonces", nargs="*", help="limiter à ces annonces (essai)")
    p.add_argument("--commons", action="store_true", help="télécharger aussi les images de Wikimedia Commons")
    a = p.parse_args()
    asyncio.run(principal(a.annonces, a.commons))


if __name__ == "__main__":
    main()
