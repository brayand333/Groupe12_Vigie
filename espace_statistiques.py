"""Connexion à l'espace partenaire puis rejeu de l'API des statistiques en HTTP."""
import os

from vigie.collecte import BASE_URL, CODE_GROUPE, DB_PATH, USER_AGENT, ClientPoli, init_db
from vigie.espace import CHEMIN_API, enregistrer, se_connecter
from vigie.navigateur import Navigateur

mot_de_passe = os.getenv("MOT_DE_PASSE")
if not mot_de_passe:
    raise SystemExit("MOT_DE_PASSE absent du fichier .env")

init_db()
client = ClientPoli("wouri-espace", BASE_URL, USER_AGENT)

with Navigateur(client) as nav:                     # 1) connexion dans le navigateur
    cookies, jetons = se_connecter(nav, CODE_GROUPE, mot_de_passe)

client.ajouter_cookies(cookies)                     # 2) même session, en client HTTP poli
# En-têtes que le JavaScript du tableau de bord envoie avec cet appel (vus dans le navigateur)
EN_TETES_API = {"X-Requested-With": "fetch", "Referer": BASE_URL + "/espace/"}
reponse = client.get(BASE_URL + CHEMIN_API, en_tetes=EN_TETES_API)
reponse.raise_for_status()
donnees = reponse.json()

acceptees, rejetees = enregistrer(DB_PATH, donnees, jetons)
print(f"Groupe {donnees.get('groupe')}, généré le {donnees.get('genere_le')}")
print(f"{acceptees} statistiques enregistrées, {len(rejetees)} rejetées")
print("Jetons enregistrés :", sorted(list(jetons) + [CHEMIN_API]))
for brut, erreur in rejetees[:5]:
    print("  rejet :", brut, erreur)