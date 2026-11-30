"""Mission 2 : analyse du HTML sur des pages enregistrées (aucun réseau, aucun site)."""
import re

from parsel import Selector

from vigie.annonces import analyse

BASE = "http://127.0.0.1:8000"


def sel(page, nom):
    return Selector(text=page(nom))


# ---- liste ----------------------------------------------------------------------------------------------------------
def test_liste_cartes_et_pagination(page):
    r = analyse.analyser_liste(sel(page, "liste_page1.html"), BASE + "/annonces/")
    assert len(r["cartes"]) == 12
    assert r["total_annonces"] == 160
    assert r["suivante"] == BASE + "/annonces/?page=2"              # lien rel="next"
    premiere = r["cartes"][0]
    assert premiere["id"] == "A0001"
    assert premiere["prix"] == 24000                                 # « 24 000 FCFA » avec espace insécable fine
    assert premiere["url"] == BASE + "/annonce/les-ombres-de-l-harmattan-a0001"
    assert premiere["miniature"].endswith("-400.jpg")


def test_derniere_page_sans_suivante(page):
    r = analyse.analyser_liste(sel(page, "liste_page14.html"), BASE + "/annonces/?page=14")
    assert r["suivante"] is None                                     # la pagination s'arrête toute seule
    assert len(r["cartes"]) == 4 and r["cartes"][-1]["id"] == "A0160"


def test_jeton_de_la_liste(page):
    r = analyse.analyser_liste(sel(page, "liste_page1.html"), BASE + "/annonces/")
    assert re.fullmatch(r"[0-9a-f]{16}", r["controle"]["jeton"]) and r["controle"]["groupe"] == "G12"


# ---- fiche ----------------------------------------------------------------------------------------------------------
def test_fiche_champs(page):
    f = analyse.analyser_fiche(sel(page, "fiche_simple_a0001.html"), BASE + "/annonce/les-ombres-de-l-harmattan-a0001")
    assert (f["id"], f["titre"], f["auteur"]) == ("A0001", "Les ombres de l'harmattan", "Clarisse Ngono")
    assert (f["isbn"], f["prix"], f["prix_visible"], f["etat"]) == ("9782368025208", 24000, 24000, "usé")
    assert (f["partenaire"], f["partenaire_slug"], f["ville"]) == ("Bouquinerie Ndé", "bouquinerie-nde", "Yaoundé")
    assert f["publiee_le"] == "2026-09-13" and f["json_ld_present"]
    assert f["nb_photos_galerie"] == 0 and f["bandeau"] is False


def test_fiche_photos_toutes_les_tailles(page):
    f = analyse.analyser_fiche(sel(page, "fiche_simple_a0001.html"), BASE + "/annonce/x-a0001")
    largeurs = sorted(p["largeur"] for p in f["photos"])
    assert largeurs == [400, 800, 1200]                              # srcset, sans doublon avec src ni JSON-LD
    assert len({p["url"] for p in f["photos"]}) == 3
    assert all(p["url"].startswith(BASE + "/images/a/") for p in f["photos"])


def test_fiche_avec_galerie_javascript(page):
    f = analyse.analyser_fiche(sel(page, "fiche_galerie_a0133.html"), BASE + "/annonce/x-a0133")
    assert f["nb_photos_galerie"] == 2                               # les 2 photos sont chargées par JS : mission 3


def test_fiche_avec_bandeau_ne_lit_pas_le_canvas(page):
    f = analyse.analyser_fiche(sel(page, "fiche_bandeau_a0156.html"), BASE + "/annonce/x-a0156")
    assert f["bandeau"] is True
    # Le prix promotionnel n'existe que dans le rendu : rien du canvas (data-v) n'est extrait ni décodé.
    assert "Jz06PyZRABAHBkdPMzEvbA" not in repr(f)
    assert f["prix"] == f["prix_visible"] == 4500


def test_jeton_meta_seulement(page):
    f = analyse.analyser_fiche(sel(page, "fiche_simple_a0001.html"), BASE + "/annonce/x-a0001")
    assert f["controle"] == {"jeton": "28d5d02605cb99bf", "groupe": "G12"}
    assert "NAAbBhvuhlxXFgEGBgcMQRIKEgZOW0RFLR0H" not in repr(f)    # le canvas du jeton visuel n'est pas lu


def test_fiche_degradee_ne_leve_pas(page):
    html = page("fiche_simple_a0001.html")
    html = re.sub(r'<script type="application/ld\+json">.*?</script>', "", html, flags=re.S)
    f = analyse.analyser_fiche(Selector(text=html), BASE + "/annonce/x-a0001")
    assert f["json_ld_present"] is False
    assert f["prix"] == 24000 and f["isbn"] == "9782368025208"       # repli sur le texte de la page


def test_page_vide_ne_leve_pas():
    f = analyse.analyser_fiche(Selector(text="<html><body></body></html>"), BASE + "/annonce/vide")
    assert f["id"] is None and f["photos"] == [] and f["controle"] is None


# ---- partenaires ----------------------------------------------------------------------------------------------------
def test_liste_des_partenaires(page):
    liens = analyse.liens_partenaires(sel(page, "partenaires.html"), BASE + "/partenaires/")
    assert len(liens) == 9 and liens[0] == BASE + "/partenaire/librairie-saint-esprit"


def test_page_partenaire(page):
    p = analyse.analyser_partenaire(sel(page, "partenaire_bouquinerie-nde.html"), BASE + "/partenaire/bouquinerie-nde")
    assert (p["id"], p["nom"], p["ville"], p["quartier"]) == ("P02", "Bouquinerie Ndé", "Yaoundé", "Mvog-Mbi")
    assert p["depuis"] == "2026-09-06" and p["nb_annonces_affiche"] == 15
    assert len(p["photos"]) == 6 and {x["largeur"] for x in p["photos"]} == {400, 800, 1200}
    assert "origine inconnue" in p["photos"][0]["legende"]
    assert p["controle"]["jeton"] == "d584f573df0cb60f"


# ---- utilitaires ----------------------------------------------------------------------------------------------------
def test_entier_et_largeur():
    assert analyse.entier("24\u202f000 FCFA") == 24000 and analyse.entier("Prix : 4 500 FCFA") == 4500
    assert analyse.entier("gratuit") is None
    assert analyse.largeur_url("/images/a/p1-800.jpg") == 800 and analyse.largeur_url("/images/a/p1.jpg") is None
    assert analyse.chemin("http://h/annonces/?page=2") == "/annonces/?page=2"
