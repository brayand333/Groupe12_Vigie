
"""Captures des fiches d'annonces avec Playwright."""

import hashlib
from datetime import datetime, timezone
from pathlib import Path

from playwright.sync_api import sync_playwright


DOSSIER_CAPTURES = Path("data/captures")


def capturer_annonce(
    url: str,
    annonce_id: str,
    base,
    largeur: int = 1366,
    hauteur: int = 900,
) -> Path:
    """Visite une annonce, charge sa galerie et enregistre une capture."""

    DOSSIER_CAPTURES.mkdir(parents=True, exist_ok=True)
    chemin = DOSSIER_CAPTURES / f"{annonce_id}.png"

    with sync_playwright() as playwright:
        navigateur = playwright.chromium.launch(headless=True)
        page = navigateur.new_page(
            viewport={"width": largeur, "height": hauteur},
            device_scale_factor=1,
        )

        try:
            page.goto(url, wait_until="networkidle", timeout=60000)

            # Défilement dynamique pour charger les images progressivement.
            hauteur_precedente = 0
            tours_stables = 0
            position = 0
            nombre_tours = 0

            while tours_stables < 3 and nombre_tours < 30:
                hauteur_actuelle = page.locator("body").evaluate(
                    "(element) => element.scrollHeight"
                )

                position = min(position + 600, hauteur_actuelle)
                page.evaluate(
                    "(y) => window.scrollTo(0, y)", position
                )
                page.wait_for_timeout(700)

                nouvelle_hauteur = page.locator("body").evaluate(
                    "(element) => element.scrollHeight"
                )

                if nouvelle_hauteur == hauteur_precedente:
                    tours_stables += 1
                else:
                    tours_stables = 0

                hauteur_precedente = nouvelle_hauteur
                nombre_tours += 1

            # Attendre les images présentes dans la page.
            page.evaluate("""
                () => Promise.all(
                    Array.from(document.images).map(image => {
                        if (image.complete) return Promise.resolve();
                        return new Promise(resolve => {
                            image.addEventListener("load", resolve, {once: true});
                            image.addEventListener("error", resolve, {once: true});
                        });
                    })
                )
            """)

            page.evaluate("window.scrollTo(0, 0)")
            page.wait_for_timeout(500)

            page.screenshot(path=str(chemin.resolve()), full_page=True)

            empreinte = hashlib.sha256(
                chemin.read_bytes()
            ).hexdigest()

            with base.c:
                base.c.execute(
                    """
                    INSERT INTO captures
                        (annonce, chemin, sha256, date, url, navigateur)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT(annonce, chemin) DO UPDATE SET
                        sha256 = excluded.sha256,
                        date = excluded.date,
                        url = excluded.url,
                        navigateur = excluded.navigateur
                    """,
                    (
                        annonce_id,
                        str(chemin),
                        empreinte,
                        datetime.now(timezone.utc).isoformat(),
                        url,
                        "Playwright Chromium",
                    ),
                )

            return chemin.resolve()

        finally:
            navigateur.close()
