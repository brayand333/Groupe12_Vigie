
"""Connexion partenaire, interception et rejeu HTTP de l'API statistiques."""

from datetime import datetime, timezone

from playwright.sync_api import sync_playwright

from vigie.annonces.base import Base
from vigie.commun import ClientSync, Journal, charger, regles


def collecter_statistiques():
    cfg = charger()
    base = Base(cfg.base_donnees)
    journal = Journal(cfg.base_donnees)

    client = None

    try:
        base_url = cfg.base_wouri.rstrip("/")
        url_connexion = base_url + "/espace/connexion"
        url_api = base_url + "/espace/api/statistiques"

        with sync_playwright() as playwright:
            navigateur = playwright.chromium.launch(headless=True)

            try:
                contexte = navigateur.new_context()
                page = contexte.new_page()

                print("Ouverture de l'espace partenaire...")

                page.goto(
                    url_connexion,
                    wait_until="networkidle",
                    timeout=60000,
                )

                page.locator('input[name="identifiant"]').fill(cfg.groupe)
                page.locator('input[name="mot_de_passe"]').fill(
                    cfg.mot_de_passe_partenaire
                )

                print("Connexion et interception de la véritable requête API...")

                # On attend la réponse réellement déclenchée par le tableau
                # de bord après la soumission du formulaire.
                with page.expect_response(
                    lambda response: (
                        response.url.split("?")[0] == url_api
                    ),
                    timeout=60000,
                ) as attente:
                    page.locator('button[type="submit"]').click()

                reponse_navigateur = attente.value

                page.wait_for_load_state(
                    "networkidle",
                    timeout=60000,
                )

                if "/connexion" in page.url:
                    raise RuntimeError(
                        "La connexion partenaire n'a pas abouti."
                    )

                if reponse_navigateur.status != 200:
                    raise RuntimeError(
                        "L'API du navigateur a répondu avec le statut "
                        f"{reponse_navigateur.status}."
                    )

                # Récupération des véritables en-têtes de la requête AJAX.
                entetes_originaux = (
                    reponse_navigateur.request.all_headers()
                )

                requested_with = entetes_originaux.get(
                    "x-requested-with"
                )

                if not requested_with:
                    raise RuntimeError(
                        "L'en-tête X-Requested-With est absent "
                        "de la requête réelle du navigateur."
                    )

                methode = reponse_navigateur.request.method

                if methode.upper() != "GET":
                    raise RuntimeError(
                        f"Méthode API inattendue : {methode}"
                    )

                # Récupération des cookies de la session authentifiée.
                cookies = contexte.cookies([url_api])

                cookie_header = "; ".join(
                    f"{cookie['name']}={cookie['value']}"
                    for cookie in cookies
                )

                if not cookie_header:
                    raise RuntimeError(
                        "Aucun cookie de session disponible."
                    )

                # On conserve les informations utiles de la véritable
                # requête AJAX pour son rejeu avec ClientSync.
                entetes_rejeu = {
                    "Cookie": cookie_header,
                    "X-Requested-With": requested_with,
                    "Accept": entetes_originaux.get(
                        "accept",
                        "application/json",
                    ),
                    "Referer": entetes_originaux.get(
                        "referer",
                        base_url + "/espace/",
                    ),
                }

                print("Connexion partenaire confirmée.")
                print("Requête API interceptée :", methode)
                print("Réponse initiale :", reponse_navigateur.status)
                print("Cookies de session récupérés.")

            finally:
                navigateur.close()

        # Rejeu de la requête avec notre client HTTP.
        # Celui-ci conserve les règles de politesse et robots.txt.
        print("\nRejeu de la requête avec ClientSync...")

        client = ClientSync(
            regles(cfg)["wouri"],
            journal,
        )

        reponse_http = client.get(
            url_api,
            headers=entetes_rejeu,
        )

        print("Statut du rejeu HTTP :", reponse_http.status_code)

        if reponse_http.status_code != 200:
            raise RuntimeError(
                "Le rejeu HTTP a échoué : "
                f"{reponse_http.status_code} - "
                f"{reponse_http.text[:500]}"
            )

        donnees = reponse_http.json()

        if not isinstance(donnees, dict):
            raise ValueError(
                "La réponse de l'API n'est pas un objet JSON."
            )

        # Vérification facultative du groupe si l'API le fournit.
        groupe_api = donnees.get("groupe")

        if groupe_api is not None and groupe_api != cfg.groupe:
            raise ValueError(
                f"Groupe inattendu dans la réponse : {groupe_api}"
            )

        statistiques = donnees.get("annonces")

        if not isinstance(statistiques, list):
            raise ValueError(
                "La réponse API ne contient pas une liste 'annonces'."
            )

        champs = (
            "annonce",
            "vues",
            "clics",
            "ajouts_panier",
            "ventes",
        )

        for item in statistiques:
            if not isinstance(item, dict):
                raise ValueError(
                    "Une ligne de statistiques n'est pas un objet."
                )

            if any(champ not in item for champ in champs):
                raise ValueError(
                    "Une ligne de statistiques est incomplète."
                )

            if not isinstance(item["annonce"], str) or not item["annonce"]:
                raise ValueError(
                    "Identifiant d'annonce invalide."
                )

            for champ in champs[1:]:
                valeur = item[champ]

                if (
                    not isinstance(valeur, int)
                    or isinstance(valeur, bool)
                    or valeur < 0
                ):
                    raise ValueError(
                        f"Valeur invalide pour {champ}."
                    )

        # Enregistrement des statistiques issues du rejeu HTTP,
        # et non de la réponse récupérée directement par Playwright.
        date_collecte = datetime.now(
            timezone.utc
        ).isoformat(timespec="seconds")

        base.enregistrer_statistiques(
            statistiques,
            date_collecte,
        )

        print("\n--- RÉSULTAT DU REJEU HTTP ---")
        print("Statistiques reçues :", len(statistiques))
        print(
            "Statistiques enregistrées :",
            len(statistiques),
        )
        print(
            "Total des enregistrements en base :",
            base.compter("statistiques_partenaires"),
        )
        print("Rejeu HTTP réussi.")

    finally:
        base.fermer()
        journal._c.close()


if __name__ == "__main__":
    collecter_statistiques()
