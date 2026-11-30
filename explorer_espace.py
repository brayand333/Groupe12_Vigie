"""Observe l'espace partenaire : formulaire, connexion, appels d'API du tableau de bord."""
import json
import os

from vigie.collecte import BASE_URL, CODE_GROUPE, USER_AGENT, ClientPoli
from vigie.navigateur import Navigateur

mot_de_passe = os.getenv("MOT_DE_PASSE")
if not mot_de_passe:
    raise SystemExit("MOT_DE_PASSE absent du fichier .env")

client = ClientPoli("wouri-navigateur", BASE_URL, USER_AGENT)
appels = []

with Navigateur(client) as nav:
    page = nav._ctx.new_page()
    page.on("response", lambda r: appels.append(r)
            if r.request.resource_type in ("fetch", "xhr") else None)

    page.goto(BASE_URL + "/espace/connexion")
    formulaires = page.eval_on_selector_all(
        "form",
        """fs => fs.map(f => ({action: f.getAttribute('action'), methode: f.method,
            champs: Array.from(f.elements).filter(e => e.name).map(e => ({nom: e.name, type: e.type}))}))""")
    print("=== FORMULAIRES (noms des champs, sans valeurs) ===")
    print(json.dumps(formulaires, ensure_ascii=False, indent=1))

    champ_id = page.locator("input:not([type=password]):not([type=hidden]):not([type=submit])"
                            ":not([type=checkbox])").first
    champ_id.fill(CODE_GROUPE)
    page.fill("input[type=password]", mot_de_passe)
    page.locator("button[type=submit], input[type=submit]").first.click()
    page.wait_for_load_state("networkidle")

    print("\n=== APRÈS CONNEXION ===")
    print("Adresse :", page.url)
    print("Titre   :", page.title())
    print("Cookies (noms seulement) :", [c["name"] for c in nav._ctx.cookies()])
    print("Texte de la page :\n", page.inner_text("body")[:1200])

    print("\n=== APPELS fetch/XHR DU TABLEAU DE BORD ===")
    for r in appels:
        print(r.request.method, r.url, "->", r.status)
        try:
            print("   ", r.text()[:700])
        except Exception as e:
            print("    (corps illisible :", e, ")")
    page.close()