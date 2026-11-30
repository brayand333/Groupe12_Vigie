"""Base SQLite de la Vigie (partie Mission 2). Chaque écriture est un « upsert » : relancer la collecte le même jour
met à jour les lignes existantes au lieu d'en créer de nouvelles (exigence de la Mission 6)."""
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS annonces(
  id TEXT PRIMARY KEY, url TEXT NOT NULL, titre TEXT NOT NULL, auteur TEXT, isbn TEXT NOT NULL,
  prix INTEGER NOT NULL, devise TEXT NOT NULL, etat TEXT NOT NULL,
  partenaire_slug TEXT NOT NULL, partenaire TEXT NOT NULL, ville TEXT NOT NULL,
  publiee_le TEXT NOT NULL, description TEXT, nb_photos_galerie INTEGER NOT NULL DEFAULT 0,
  bandeau INTEGER NOT NULL DEFAULT 0, incoherences TEXT NOT NULL DEFAULT '',
  premiere_collecte TEXT NOT NULL, date_collecte TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS photos(
  annonce TEXT NOT NULL, url TEXT NOT NULL, largeur INTEGER, origine TEXT NOT NULL DEFAULT 'fiche',
  PRIMARY KEY(annonce, url));
CREATE TABLE IF NOT EXISTS partenaires(
  id TEXT PRIMARY KEY, slug TEXT NOT NULL UNIQUE, url TEXT NOT NULL, nom TEXT NOT NULL, ville TEXT NOT NULL,
  quartier TEXT, depuis TEXT NOT NULL, description TEXT, nb_annonces_affiche INTEGER NOT NULL,
  date_collecte TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS photos_partenaires(
  partenaire TEXT NOT NULL, url TEXT NOT NULL, largeur INTEGER, legende TEXT,
  PRIMARY KEY(partenaire, url));
CREATE TABLE IF NOT EXISTS controles(
  chemin TEXT NOT NULL, jeton TEXT NOT NULL, jour TEXT NOT NULL, source TEXT NOT NULL,
  PRIMARY KEY(chemin, jour, source));
CREATE TABLE IF NOT EXISTS rejets(
  url TEXT NOT NULL, jour TEXT NOT NULL, motif TEXT NOT NULL, detail TEXT,
  PRIMARY KEY(url, jour));
CREATE TABLE IF NOT EXISTS captures(
  annonce TEXT NOT NULL,
  chemin TEXT NOT NULL,
  sha256 TEXT NOT NULL,
  date TEXT NOT NULL,
  url TEXT NOT NULL,
  navigateur TEXT NOT NULL,
  PRIMARY KEY(annonce, chemin));
CREATE TABLE IF NOT EXISTS statistiques_partenaires(
  annonce TEXT NOT NULL,
  vues INTEGER NOT NULL,
  clics INTEGER NOT NULL,
  ajouts_panier INTEGER NOT NULL,
  ventes INTEGER NOT NULL,
  date_collecte TEXT NOT NULL,
  PRIMARY KEY(annonce, date_collecte));
"""

# Photos de la mission 2 : elles sont remplacées à chaque collecte. Celles de la mission 3 (galerie) sont conservées.
ORIGINES_MISSION_2 = ("liste", "fiche", "json-ld")


def maintenant():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Base:
    def __init__(self, chemin=":memory:"):
        if chemin != ":memory:":
            Path(chemin).parent.mkdir(parents=True, exist_ok=True)
        self.c = sqlite3.connect(chemin, timeout=30)
        self.c.executescript(SCHEMA)
        self.c.commit()

    def fermer(self):
        self.c.close()

    def compter(self, table):
        return self.c.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    # --- écritures --------------------------------------------------------------------------------------------
    def enregistrer_annonce(self, a, date_collecte=None):
        """`a` : modèle Annonce validé."""
        t = date_collecte or maintenant()
        with self.c:
            self.c.execute(
                """INSERT INTO annonces(id,url,titre,auteur,isbn,prix,devise,etat,partenaire_slug,partenaire,ville,
                     publiee_le,description,nb_photos_galerie,bandeau,incoherences,premiere_collecte,date_collecte)
                   VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET url=excluded.url, titre=excluded.titre, auteur=excluded.auteur,
                     isbn=excluded.isbn, prix=excluded.prix, devise=excluded.devise, etat=excluded.etat,
                     partenaire_slug=excluded.partenaire_slug, partenaire=excluded.partenaire, ville=excluded.ville,
                     publiee_le=excluded.publiee_le, description=excluded.description,
                     nb_photos_galerie=excluded.nb_photos_galerie, bandeau=excluded.bandeau,
                     incoherences=excluded.incoherences, date_collecte=excluded.date_collecte""",
                (a.id, a.url, a.titre, a.auteur, a.isbn, a.prix, a.devise, a.etat, a.partenaire_slug, a.partenaire,
                 a.ville, a.publiee_le.isoformat(), a.description, a.nb_photos_galerie, int(a.bandeau),
                 a.incoherences, t, t))
            marques = ",".join("?" * len(ORIGINES_MISSION_2))
            self.c.execute(f"DELETE FROM photos WHERE annonce=? AND origine IN ({marques})",
                           (a.id, *ORIGINES_MISSION_2))
            self.c.executemany(
                "INSERT INTO photos(annonce,url,largeur,origine) VALUES(?,?,?,?) "
                "ON CONFLICT(annonce,url) DO UPDATE SET largeur=excluded.largeur",
                [(a.id, p.url, p.largeur, p.origine) for p in a.photos])

    def enregistrer_partenaire(self, p, date_collecte=None):
        t = date_collecte or maintenant()
        with self.c:
            self.c.execute(
                """INSERT INTO partenaires(id,slug,url,nom,ville,quartier,depuis,description,nb_annonces_affiche,date_collecte)
                   VALUES(?,?,?,?,?,?,?,?,?,?)
                   ON CONFLICT(id) DO UPDATE SET slug=excluded.slug, url=excluded.url, nom=excluded.nom,
                     ville=excluded.ville, quartier=excluded.quartier, depuis=excluded.depuis,
                     description=excluded.description, nb_annonces_affiche=excluded.nb_annonces_affiche,
                     date_collecte=excluded.date_collecte""",
                (p.id, p.slug, p.url, p.nom, p.ville, p.quartier, p.depuis.isoformat(), p.description,
                 p.nb_annonces_affiche, t))
            self.c.execute("DELETE FROM photos_partenaires WHERE partenaire=?", (p.id,))
            self.c.executemany("INSERT OR REPLACE INTO photos_partenaires(partenaire,url,largeur,legende) VALUES(?,?,?,?)",
                               [(p.id, ph.url, ph.largeur, getattr(ph, "legende", None)) for ph in p.photos])

    def enregistrer_controle(self, c):
        with self.c:
            self.c.execute("INSERT OR REPLACE INTO controles(chemin,jeton,jour,source) VALUES(?,?,?,?)",
                           (c.chemin, c.jeton, c.jour.isoformat(), c.source))

    def enregistrer_rejet(self, url, jour, motif, detail=None):
        with self.c:
            self.c.execute("INSERT OR REPLACE INTO rejets(url,jour,motif,detail) VALUES(?,?,?,?)",
                           (url, jour, motif, json.dumps(detail, ensure_ascii=False, default=str) if detail else None))

    def enregistrer_statistiques(self, statistiques, date_collecte=None):
        """Enregistre un instantan? des statistiques du tableau de bord partenaire."""
        t = date_collecte or maintenant()
        lignes = [
            (
                item["annonce"],
                item["vues"],
                item["clics"],
                item["ajouts_panier"],
                item["ventes"],
                t,
            )
            for item in statistiques
        ]
        with self.c:
            self.c.executemany(
                """INSERT INTO statistiques_partenaires
                   (annonce, vues, clics, ajouts_panier, ventes, date_collecte)
                   VALUES (?, ?, ?, ?, ?, ?)
                   ON CONFLICT(annonce, date_collecte) DO UPDATE SET
                     vues=excluded.vues,
                     clics=excluded.clics,
                     ajouts_panier=excluded.ajouts_panier,
                     ventes=excluded.ventes""",
                lignes,
            )
