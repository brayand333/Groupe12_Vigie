"""Observe la requête exacte de l'API du tableau de bord (en-têtes) et le JavaScript qui l'envoie."""
import os
import re

from lxml import html as lxml_html

from vigie.collecte import BASE_URL, CODE_GROUPE, USER_AGENT, ClientPoli
from vigie.navigateur import Navigateur

mot_de_passe = os.getenv("MOT_DE_PASSE")
if not mot_de_passe:
    raise SystemExit("MOT_DE_PASSE absent du fichier .env")

client = ClientPoli("wouri-navigateur", BASE_URL, USER_AGENT)
requetes = []

with Navigateur(client) as nav:
    page = nav._ctx.new_page()
    page.on("request", lambda r: requetes.append(r) if r.resource_type in ("fetch", "xhr") else None)
    page.goto(BASE_URL + "/espace/connexion")
    page.locator("input[name=identifiant]").fill(CODE_GROUPE)
    page.locator("input[name=mot_de_passe]").fill(mot_de_passe)
    page.locator("button[type=submit], input[type=submit]").first.click()
    page.wait_for_load_state("networkidle")
    html_page = page.content()
    adresse_page = page.url

    print("=== REQUÊTES fetch/XHR ENVOYÉES PAR LE NAVIGATEUR ===")
    for r in requetes:
        print(r.method, r.url)
        for nom, valeur in sorted(r.all_headers().items()):
            if nom == "cookie":
                valeur = "<noms : " + ", ".join(c.split("=")[0].strip() for c in valeur.split(";")) + ">"
            print(f"   {nom}: {valeur}")
        if r.post_data:
            print("   corps :", r.post_data[:300])
    page.close()

print("\n=== JAVASCRIPT DE LA PAGE", adresse_page, "===")
arbre = lxml_html.fromstring(html_page)
for code in arbre.xpath("//script[not(@src)]/text()"):
    if code.strip():
        print("[script intégré]\n", code.strip()[:2500])
for src in arbre.xpath("//script/@src"):
    adresse = src if src.startswith("http") else BASE_URL + src
    texte = client.get(adresse).text
    print(f"\n[script {src}]\n", texte[:3500])