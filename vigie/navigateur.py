"""Navigateur piloté (Playwright) avec les mêmes règles de politesse que le client HTTP."""
import hashlib
import os
import sqlite3
from datetime import date
from pathlib import Path

from playwright.sync_api import TimeoutError as DelaiDepasse
from playwright.sync_api import sync_playwright

from collecte_scrapy.pipelines import SCHEMA as SCHEMA_COLLECTE
from vigie.analyse import extraire_photos
from vigie.collecte import DB_PATH, init_db

FENETRE = {"width": 1280, "height": 900}   # fixées : captures comparables d'un jour à l'autre
ECHELLE = 1
CANAL = os.getenv("NAVIGATEUR_CANAL", "msedge")   # "" : Chromium installé par Playwright
DOSSIER_CAPTURES = os.getenv("DOSSIER_CAPTURES", "captures")

SCHEMA_CAPTURES = """
CREATE TABLE IF NOT EXISTS captures (
    annonce TEXT, chemin TEXT, sha256 TEXT, date TEXT, url TEXT, navigateur TEXT,
    PRIMARY KEY (annonce, date));
"""

DEFILEMENT = """async () => {
  for (let y = 0; y < document.body.scrollHeight; y += 400) {
    window.scrollTo(0, y);
    await new Promise(r => setTimeout(r, 150));
  }
  window.scrollTo(0, 0);
}"""


class Navigateur:
    def __init__(self, client, canal=CANAL, db_path=DB_PATH):
        self.client = client
        self.canal = canal or None
        self.db_path = db_path
        self.refuses = []      # adresses que le robots.txt interdit et qu'on n'a pas demandées

    def __enter__(self):
        init_db(self.db_path)
        with sqlite3.connect(self.db_path) as db:
            db.executescript(SCHEMA_COLLECTE + SCHEMA_CAPTURES)
        self.client.crawl_delay()   # charge le robots.txt avant la première page
        self._pw = sync_playwright().start()
        self._nav = self._pw.chromium.launch(channel=self.canal, headless=True)
        self.version = f"{self.canal or 'chromium'} {self._nav.version}"
        self._ctx = self._nav.new_context(
            user_agent=self.client.user_agent, viewport=FENETRE, device_scale_factor=ECHELLE,
            locale="fr-FR", timezone_id="Africa/Douala", color_scheme="light",
            reduced_motion="reduce")
        self._ctx.route("**/*", self._filtrer)
        self._ctx.on("response", self._journaliser)
        return self

    def __exit__(self, *erreur):
        self._ctx.close()
        self._nav.close()
        self._pw.stop()

    # -- politesse appliquée à CHAQUE requête du navigateur (page, scripts, images) --
    def _filtrer(self, route):
        url = route.request.url
        if not url.startswith(self.client.base_url):
            route.abort()                      # on ne sort pas du site
        elif not self.client.autorise(url):
            self.refuses.append(url)
            route.abort()
        else:
            self.client.attendre_creneau()     # même rythme que le client HTTP
            route.continue_()

    def _journaliser(self, reponse):
        taille = int(reponse.headers.get("content-length", 0) or 0)
        self.client.journaliser(reponse.url, reponse.status, taille, 0)

    # -- une fiche --
    def _charger_galerie(self, page):
        suite = page.locator(".galerie-suite")
        if suite.count():
            suite.first.scroll_into_view_if_needed()
            try:
                page.wait_for_selector(".galerie-suite img", timeout=15000)
            except DelaiDepasse:
                pass                            # galerie vide : on capture quand même
        page.evaluate(DEFILEMENT)              # déclenche le chargement paresseux
        page.wait_for_load_state("networkidle")
        page.wait_for_function("Array.from(document.images).every(i => i.complete)")

    def capturer_fiche(self, url, sku):
        page = self._ctx.new_page()
        try:
            page.goto(url, wait_until="load")
            self._charger_galerie(page)
            html = page.content()
            chemin = Path(DOSSIER_CAPTURES) / f"{sku}_{date.today().isoformat()}.png"
            chemin.parent.mkdir(parents=True, exist_ok=True)
            page.locator("article.annonce").screenshot(path=str(chemin))
        finally:
            page.close()
        sha = hashlib.sha256(chemin.read_bytes()).hexdigest()
        photos = extraire_photos(html, url)
        with sqlite3.connect(self.db_path) as db:
            db.execute("INSERT OR REPLACE INTO captures VALUES (?,?,?,?,?,?)",
                       (sku, str(chemin), sha, date.today().isoformat(), url, self.version))
            for adresse, largeur in photos:
                db.execute("INSERT OR REPLACE INTO photos VALUES (?,?,?)",
                           (sku, adresse, largeur))
        return {"sku": sku, "chemin": str(chemin), "sha256": sha, "photos": len(photos)}