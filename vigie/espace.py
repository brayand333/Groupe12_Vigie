"""Espace partenaire : connexion par le navigateur, puis rejeu de l'API interne en HTTP."""
import sqlite3
from datetime import date
from urllib.parse import urlparse

from lxml import html as lxml_html
from pydantic import BaseModel, Field, ValidationError

SCHEMA = """
CREATE TABLE IF NOT EXISTS statistiques (
    annonce TEXT, vues INTEGER, clics INTEGER, ajouts_panier INTEGER, ventes INTEGER,
    jour TEXT, genere_le TEXT, PRIMARY KEY (annonce, jour));
"""
CHEMIN_API = "/espace/api/statistiques"


class ConnexionRefusee(Exception):
    """Le site n'a pas accepté l'identifiant ou le mot de passe."""


class Statistique(BaseModel):
    annonce: str = Field(pattern=r"^A\d{4}$")
    vues: int = Field(ge=0)
    clics: int = Field(ge=0)
    ajouts_panier: int = Field(ge=0)
    ventes: int = Field(ge=0)


def _jeton(page):
    trouve = lxml_html.fromstring(page.content()).xpath('//meta[@name="wouri-controle"]/@content')
    return trouve[0] if trouve else None


def se_connecter(nav, identifiant, mot_de_passe):
    """Ouvre la session dans le navigateur. Retourne (cookies, {chemin: jeton})."""
    base = nav.client.base_url
    jetons = {}
    page = nav._ctx.new_page()
    try:
        page.goto(base + "/espace/connexion")
        jetons["/espace/connexion"] = _jeton(page)
        page.locator("input[name=identifiant]").fill(identifiant)
        page.locator("input[name=mot_de_passe]").fill(mot_de_passe)
        page.locator("button[type=submit], input[type=submit]").first.click()
        page.wait_for_load_state("networkidle")
        if "/connexion" in page.url:
            raise ConnexionRefusee(page.url)
        jetons[urlparse(page.url).path] = _jeton(page)
    finally:
        page.close()
    return nav._ctx.cookies(), {k: v for k, v in jetons.items() if v}


def enregistrer(db_path, donnees, jetons):
    """Valide et enregistre les statistiques et les jetons. Retourne (acceptees, rejetees)."""
    jour = date.today().isoformat()
    acceptees, rejetees = 0, []
    with sqlite3.connect(db_path) as db:
        db.executescript(SCHEMA)
        db.execute("""CREATE TABLE IF NOT EXISTS controles (
            chemin TEXT, jeton TEXT, jour TEXT, source TEXT, PRIMARY KEY (chemin, jour, source))""")
        for brut in donnees.get("annonces", []):
            try:
                s = Statistique(**brut)
            except ValidationError as erreur:
                rejetees.append((brut, str(erreur)[:200]))
                continue
            db.execute("INSERT OR REPLACE INTO statistiques VALUES (?,?,?,?,?,?,?)",
                       (s.annonce, s.vues, s.clics, s.ajouts_panier, s.ventes, jour,
                        donnees.get("genere_le")))
            acceptees += 1
        if donnees.get("controle"):
            jetons = {**jetons, CHEMIN_API: donnees["controle"]}
        for chemin, jeton in jetons.items():
            db.execute("INSERT OR REPLACE INTO controles VALUES (?,?,?,?)",
                       (chemin, jeton, jour, "wouri"))
    return acceptees, rejetees