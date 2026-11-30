"""Diagnostic du rendu acheteur et des appels réseau Wouri."""

import json
from playwright.sync_api import sync_playwright

URL = "http://127.0.0.1:8000/annonce/le-chant-des-manguiers-a0012"


def diagnostiquer():
    appels_api = []

    with sync_playwright() as p:
        navigateur = p.chromium.launch(headless=True)
        page = navigateur.new_page(
            viewport={"width": 1366, "height": 900},
            device_scale_factor=1,
        )

        try:
            def observer_reponse(response):
                if "api" in response.url.lower():
                    appels_api.append({
                        "url": response.url,
                        "status": response.status,
                        "type": response.headers.get("content-type", ""),
                    })

            page.on("response", observer_reponse)
            page.goto(URL, wait_until="networkidle", timeout=60000)

            precedent = -1
            stable = 0

            for _ in range(40):
                nombre = page.locator("img").count()

                if nombre == precedent:
                    stable += 1
                else:
                    stable = 0

                precedent = nombre

                if stable >= 3:
                    break

                page.mouse.wheel(0, 1200)
                page.wait_for_timeout(800)

            images = page.locator("img").evaluate_all("""
                elements => elements.map(img => ({
                    src: img.getAttribute("src"),
                    currentSrc: img.currentSrc,
                    srcset: img.getAttribute("srcset"),
                    alt: img.getAttribute("alt")
                }))
            """)

            boutons = page.locator("button").evaluate_all("""
                elements => elements.map(b => ({
                    texte: b.innerText,
                    aria: b.getAttribute("aria-label"),
                    classe: b.className
                }))
            """)

            selecteurs = [
                "main", "article", ".annonce", ".galerie",
                "[class*=galerie]", "[class*=photo]"
            ]

            elements = {
                selecteur: page.locator(selecteur).count()
                for selecteur in selecteurs
            }

            print(json.dumps({
                "titre_page": page.title(),
                "url_finale": page.url,
                "images_chargees": len(images),
                "images": images,
                "boutons": boutons,
                "selecteurs": elements,
                "appels_api": appels_api,
            }, ensure_ascii=False, indent=2))

        finally:
            navigateur.close()


if __name__ == "__main__":
    diagnostiquer()
