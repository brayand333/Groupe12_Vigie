"""Mission 2 : pipelines et base SQLite. Deuxième exécution sans doublon ; rejets journalisés ; photos conservées."""
import copy

import pytest
from scrapy.exceptions import DropItem

from vigie.annonces.base import Base
from vigie.annonces.pipelines import SqlitePipeline, ValidationPipeline
from test_annonces_modeles import BONNE


def item_annonce(**modifs):
    d = copy.deepcopy(BONNE)
    d.update(modifs)
    return {"genre": "annonce", **d}


def controle(chemin="/annonces/", jeton="8133aec2ff789bac", jour="2026-11-30", source="meta-html"):
    return {"genre": "controle", "chemin": chemin, "jeton": jeton, "jour": jour, "source": source}


@pytest.fixture
def chaine():
    base = Base()
    valide = ValidationPipeline(base, jour=lambda: "2026-11-30")
    ecrit = SqlitePipeline(base, horodatage=lambda: "2026-11-30T10:00:00+00:00")
    def passer(item):
        return ecrit.process_item(valide.process_item(item))
    return base, passer


def test_annonce_enregistree_avec_date_de_collecte_et_photos(chaine):
    base, passer = chaine
    passer(item_annonce())
    assert base.compter("annonces") == 1 and base.compter("photos") == 1
    ligne = base.c.execute("SELECT id, prix, publiee_le, date_collecte FROM annonces").fetchone()
    assert ligne == ("A0001", 24000, "2026-09-13", "2026-11-30T10:00:00+00:00")


def test_seconde_execution_le_meme_jour_sans_doublon(chaine):
    base, passer = chaine
    for _ in range(2):
        passer(item_annonce())
        passer(controle())
        passer({"genre": "partenaire", "id": "P02", "slug": "b", "url": "http://h/p", "nom": "B", "ville": "Yaoundé",
                "depuis": "2026-09-06", "nb_annonces_affiche": 1,
                "photos": [{"url": "http://h/v.jpg", "largeur": 400, "origine": "ville"}]})
    assert [base.compter(t) for t in ("annonces", "photos", "controles", "partenaires", "photos_partenaires")] == [1, 1, 1, 1, 1]


def test_reexecution_met_a_jour_le_prix_sans_perdre_la_premiere_collecte(chaine):
    base, passer = chaine
    passer(item_annonce())
    SqlitePipeline(base, horodatage=lambda: "2026-12-01T08:00:00+00:00").process_item(
        ValidationPipeline(base).process_item(item_annonce(prix=26000)))
    assert base.compter("annonces") == 1
    assert base.c.execute("SELECT prix, premiere_collecte, date_collecte FROM annonces").fetchone() == \
        (26000, "2026-11-30T10:00:00+00:00", "2026-12-01T08:00:00+00:00")


def test_photo_retiree_du_site_disparait_mais_pas_la_galerie_de_la_mission_3(chaine):
    base, passer = chaine
    passer(item_annonce(photos=[{"url": "http://h/a-400.jpg", "largeur": 400, "origine": "fiche"},
                                {"url": "http://h/a-800.jpg", "largeur": 800, "origine": "fiche"}]))
    base.c.execute("INSERT INTO photos VALUES('A0001','http://h/galerie-2.jpg',800,'galerie')")   # ajoutée par Playwright
    passer(item_annonce(photos=[{"url": "http://h/a-400.jpg", "largeur": 400, "origine": "fiche"}]))
    urls = {r[0] for r in base.c.execute("SELECT url FROM photos")}
    assert urls == {"http://h/a-400.jpg", "http://h/galerie-2.jpg"}


@pytest.mark.parametrize("modifs", [{"prix": 0}, {"isbn": "1234567890123"}, {"etat": "cassé"}, {"photos": []}])
def test_rejet_journalise_et_rien_en_base(chaine, modifs):
    base, passer = chaine
    with pytest.raises(DropItem):
        passer(item_annonce(**modifs))
    assert base.compter("annonces") == 0 and base.compter("photos") == 0
    url, jour, motif, detail = base.c.execute("SELECT * FROM rejets").fetchone()
    assert url == BONNE["url"] and jour == "2026-11-30" and motif


def test_motif_de_rejet_nomme_le_champ(chaine):
    base, passer = chaine
    with pytest.raises(DropItem):
        passer(item_annonce(prix=-5))
    assert "prix" in base.c.execute("SELECT motif FROM rejets").fetchone()[0]


def test_meme_rejet_deux_fois_une_seule_ligne(chaine):
    base, passer = chaine
    for _ in range(2):
        with pytest.raises(DropItem):
            passer(item_annonce(prix=0))
    assert base.compter("rejets") == 1


def test_erreur_http_est_un_rejet(chaine):
    base, passer = chaine
    with pytest.raises(DropItem):
        passer({"genre": "rejet", "url": "http://h/annonce/inconnue", "motif": "HTTP 404"})
    assert base.c.execute("SELECT motif FROM rejets").fetchone()[0] == "HTTP 404"


def test_jeton_mal_forme_rejete(chaine):
    base, passer = chaine
    with pytest.raises(DropItem):
        passer(controle(jeton="pas-un-jeton"))
    assert base.compter("controles") == 0


def test_jetons_distincts_par_jour_et_par_chemin(chaine):
    base, passer = chaine
    passer(controle(jour="2026-11-30"))
    passer(controle(jour="2026-12-01", jeton="aaaaaaaaaaaaaaaa"))
    passer(controle(chemin="/partenaires/", jeton="bbbbbbbbbbbbbbbb"))
    assert base.compter("controles") == 3


def test_genre_inconnu_ignore(chaine):
    _, passer = chaine
    with pytest.raises(DropItem):
        passer({"genre": "autre"})
