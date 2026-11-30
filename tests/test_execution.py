"""Mission 6 : commande unique et rapport, sans le site."""
import sqlite3

import pytest

from vigie.__main__ import executer, lancer_etape
from vigie.annonces.base import Base
from vigie.images.collecte import mention_credit, preparer_table_commons
from vigie.lecture.verification import preparer
from vigie.rapport import donnees, produire


def base_remplie(chemin, tmp_path):
    """Base de la Vigie avec une annonce suspecte (et sa capture), une photo GPS et une image Commons."""
    b = Base(str(chemin))
    b.c.execute("""INSERT INTO annonces(id,url,titre,isbn,prix,devise,etat,partenaire_slug,partenaire,ville,
                   publiee_le,premiere_collecte,date_collecte)
                   VALUES('A0156','u','La pirogue <b>','9782788392720',4500,'XAF','usé','p','Pages d''Akwa',
                   'Douala','2026-11-08','d','d')""")
    capture = tmp_path / "A0156.png"
    try:
        from PIL import Image
        Image.new("RGB", (1000, 760), "white").save(capture)
    except ImportError:
        capture.write_bytes(b"png")
    b.c.execute("INSERT INTO captures VALUES('A0156',?,'x','2026-11-30T08:00','u','chromium')", (str(capture),))
    b.c.execute("INSERT INTO images_telechargees(annonce,url,chemin,latitude,longitude,appareil) "
                "VALUES('A0156','/images/a/p-800.jpg','data/images/x.image',4.05,9.7,'iPhone 12')")
    preparer(b.c)
    b.c.execute("INSERT INTO verifications(annonce,prix_saisi,prix_lu,ecart,statut,date) "
                "VALUES('A0156',4500,3900,-600,'ecart','d')")
    b.c.execute("INSERT INTO suspicions VALUES('A0156','prix','prix saisi 4500, prix affiché 3900 (-600)','d')")
    preparer_table_commons(b)
    att = {"titre": "File:Port de Douala.jpg", "auteur": "Jean Ndi", "licence": "CC BY-SA 4.0",
           "url_licence": "https://creativecommons.org/licenses/by-sa/4.0",
           "page_commons": "https://commons.wikimedia.org/wiki/File:Port_de_Douala.jpg"}
    b.c.execute("INSERT INTO commons_images(page_commons,titre,auteur,licence,url_licence,credit) VALUES(?,?,?,?,?,?)",
                (att["page_commons"], att["titre"], att["auteur"], att["licence"], att["url_licence"],
                 mention_credit(att)))
    b.c.commit()
    b.fermer()


def test_une_etape_en_echec_n_arrete_pas_les_suivantes(tmp_path):
    chemin = tmp_path / "vigie.sqlite"
    base_remplie(chemin, tmp_path)
    vues = []

    def lancer(nom, commande, journal):
        vues.append(nom)
        return ("echec", 1, "site injoignable", 0.5) if nom == "captures" else ("ok", 0, "", 1.0)

    etapes = [(n, ["python"]) for n in ("collecte", "captures", "images", "lecture")]
    execution, (html, md) = executer(str(chemin), etapes, tmp_path / "journaux", tmp_path / "rapports", lancer)
    assert vues == ["collecte", "captures", "images", "lecture"]          # tout a été tenté
    c = sqlite3.connect(chemin)
    assert c.execute("SELECT etape, statut FROM etapes WHERE execution=? ORDER BY rowid", (execution,)).fetchall() \
        == [("collecte", "ok"), ("captures", "echec"), ("images", "ok"), ("lecture", "ok"), ("rapport", "ok")]
    assert c.execute("SELECT statut FROM executions WHERE id=?", (execution,)).fetchone()[0] == "1 étape(s) en échec"
    texte = md.read_text(encoding="utf-8")
    assert "captures | echec" in texte and "site injoignable" in texte and "Erreurs : 1" in texte


def test_le_rapport_contient_toutes_les_sections_exigees(tmp_path):
    chemin = tmp_path / "vigie.sqlite"
    base_remplie(chemin, tmp_path)
    d = donnees.lire(sqlite3.connect(chemin))
    assert d["compteurs"]["annonces"] == 1 and d["compteurs"]["captures"] == 1
    md = produire.markdown(d)
    assert "A0156 | prix | prix saisi 4500, prix affiché 3900" in md                 # annonce signalée
    assert "| A0156 | Pages d'Akwa | 4.05000 | 9.70000 | iPhone 12 |" in md            # photo GPS
    assert "« Port de Douala », Jean Ndi, CC BY-SA 4.0" in md                        # mention de crédit
    html_page = produire.page_html(d, tmp_path / "rapports")
    assert "La pirogue &lt;b&gt;" in html_page                                         # texte échappé
    if pytest.importorskip("PIL"):
        assert "<img src='miniatures/A0156.jpg'" in html_page                          # capture en miniature
        assert (tmp_path / "rapports" / "miniatures" / "A0156.jpg").exists()


def test_base_vide_rapport_sans_erreur(tmp_path):
    c = sqlite3.connect(tmp_path / "vide.sqlite")
    d = donnees.lire(c)
    assert d["compteurs"]["annonces"] == 0 and d["signalees"] == [] and d["commons"] == []
    assert "Aucune annonce signalée." in produire.markdown(d)


def test_seconde_execution_sans_doublon_de_donnees(tmp_path):
    chemin = tmp_path / "vigie.sqlite"
    base_remplie(chemin, tmp_path)
    for _ in range(2):
        executer(str(chemin), [("lecture", ["python"])], tmp_path / "j", tmp_path / "r",
                 lambda *a: ("ok", 0, "", 0.1))
    c = sqlite3.connect(chemin)
    assert c.execute("SELECT COUNT(*) FROM executions").fetchone()[0] == 2           # historique des exécutions
    assert c.execute("SELECT COUNT(*) FROM etapes").fetchone()[0] == 4                # 2 x (lecture + rapport)
    assert c.execute("SELECT COUNT(*) FROM suspicions").fetchone()[0] == 1           # données non dupliquées


def test_lancer_etape_reelle_journalise_l_echec(tmp_path):
    import sys
    statut, code, message, _ = lancer_etape("essai", [sys.executable, "-c", "import sys; print('boum'); sys.exit(3)"],
                                            tmp_path / "x.log")
    assert (statut, code, message) == ("echec", 3, "boum")


def test_mention_de_credit():
    assert mention_credit({"titre": "File:Marché.jpg", "auteur": "A", "licence": "CC0", "page_commons": "p"}) \
        == "« Marché », A, CC0, via Wikimedia Commons : p"
