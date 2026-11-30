"""Enregistrement des annonces, photos, jetons et rejets dans SQLite (sans doublons)."""
import sqlite3
from datetime import date
from urllib.parse import urlparse

from vigie.collecte import DB_PATH, init_db


def chemin_complet(url):
    """Chemin et paramètres d'une adresse : /annonces/?page=2 (et pas seulement /annonces/)."""
    p = urlparse(url)
    return (p.path or "/") + ("?" + p.query if p.query else "")

SCHEMA = """
CREATE TABLE IF NOT EXISTS annonces (
    sku TEXT, titre TEXT, auteur TEXT, isbn TEXT, prix INTEGER, devise TEXT,
    etat TEXT, partenaire TEXT, publiee_le TEXT, url TEXT, jeton TEXT,
    date_collecte TEXT, PRIMARY KEY (sku, date_collecte));
CREATE TABLE IF NOT EXISTS photos (
    annonce TEXT, url TEXT, largeur INTEGER, PRIMARY KEY (annonce, url));
CREATE TABLE IF NOT EXISTS controles (
    chemin TEXT, jeton TEXT, jour TEXT, source TEXT, PRIMARY KEY (chemin, jour, source));
CREATE TABLE IF NOT EXISTS rejets (
    url TEXT, erreur TEXT, date_collecte TEXT, PRIMARY KEY (url, date_collecte));
"""


class SqlitePipeline:
    def __init__(self, chemin=DB_PATH):
        self.chemin = chemin
        self.compteurs = {"annonce": 0, "rejet": 0, "controle": 0}

    def open_spider(self, spider=None):
        init_db(self.chemin)
        self.db = sqlite3.connect(self.chemin)
        self.db.executescript(SCHEMA)
        self.aujourdhui = date.today().isoformat()

    def close_spider(self, spider=None):
        self.db.commit()
        self.db.close()
        if spider is not None:
            spider.logger.info("Bilan : %s", self.compteurs)

    def process_item(self, item, spider=None):
        genre = item["type"]
        if genre == "annonce":
            a = item["annonce"]
            self.db.execute(
                "INSERT OR REPLACE INTO annonces VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
                (a["sku"], a["titre"], a["auteur"], a["isbn"], a["prix"], a["devise"],
                 a["etat"], a["partenaire"], a["publiee_le"], a["url"], a["jeton"],
                 self.aujourdhui))
            for url, largeur in item["photos"]:
                self.db.execute("INSERT OR REPLACE INTO photos VALUES (?,?,?)",
                                (a["sku"], url, largeur))
        elif genre == "controle":
            self.db.execute("INSERT OR REPLACE INTO controles VALUES (?,?,?,?)",
                            (chemin_complet(item["url"]), item["jeton"],
                             self.aujourdhui, "wouri"))
        elif genre == "rejet":
            self.db.execute("INSERT OR REPLACE INTO rejets VALUES (?,?,?)",
                            (item["url"], item["erreur"], self.aujourdhui))
        self.compteurs[genre] += 1
        self.db.commit()
        return item