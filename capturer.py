"""Capture les fiches d'annonces avec le navigateur : python capturer.py [nombre|tout]"""
import sqlite3
import sys

from vigie.collecte import BASE_URL, DB_PATH, USER_AGENT, ClientPoli
from vigie.navigateur import Navigateur

argument = sys.argv[1] if len(sys.argv) > 1 else "3"
limite = -1 if argument == "tout" else int(argument)

with sqlite3.connect(DB_PATH) as db:
    lignes = db.execute(
        "SELECT sku, url FROM annonces "
        "WHERE date_collecte = (SELECT MAX(date_collecte) FROM annonces) "
        "ORDER BY sku LIMIT ?", (limite,)).fetchall()

client = ClientPoli("wouri-navigateur", BASE_URL, USER_AGENT)
echecs = 0
with Navigateur(client) as nav:
    for sku, url in lignes:
        try:
            r = nav.capturer_fiche(url, sku)
            print(f"{sku} : {r['photos']} photos, sha256 {r['sha256'][:12]}…, {r['chemin']}")
        except Exception as erreur:      # une erreur n'interrompt pas les captures suivantes
            echecs += 1
            print(f"{sku} : ÉCHEC ({type(erreur).__name__}: {erreur})")
    print("Refusées par robots.txt :", nav.refuses)
print(f"Terminé : {len(lignes) - echecs} captures, {echecs} échecs.")