"""Démonstration de la Mission 1 contre le site lancé en local (python serveur.py)."""
import asyncio
from vigie.commun import charger, regles, ClientAsync, Journal, Interdit

cfg = charger(".env")
journal = Journal(cfg.base_donnees)


async def main():
    async with ClientAsync(regles(cfg)["wouri"], journal) as c:
        print("annonces :", (await c.get("/annonces/")).status_code)
        try:
            await c.get("/recherche?q=ab")
        except Interdit:
            print("/recherche refusé par robots.txt, aucune requête envoyée")
    for ligne in journal.lignes():
        print(ligne[:5])


asyncio.run(main())
