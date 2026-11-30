"""Mission 2 : le modèle Pydantic accepte les annonces valides et rejette les autres, avec un motif lisible."""
import copy

import pytest
from pydantic import ValidationError

from vigie.annonces.modeles import Annonce, Controle, Partenaire, isbn13_valide

BONNE = {
    "id": "A0001", "url": "http://h/annonce/x-a0001", "titre": "Les ombres de l'harmattan", "auteur": "C. Ngono",
    "isbn": "9782368025208", "prix": 24000, "devise": "XAF", "etat": "usé", "partenaire_slug": "bouquinerie-nde",
    "partenaire": "Bouquinerie Ndé", "ville": "Yaoundé", "publiee_le": "2026-09-13", "description": "Dos marqué.",
    "nb_photos_galerie": 0, "bandeau": False, "incoherences": "",
    "photos": [{"url": "http://h/images/a/p-400.jpg", "largeur": 400, "origine": "fiche"}],
}


def variante(**modifs):
    d = copy.deepcopy(BONNE)
    d.update(modifs)
    return d


def test_annonce_valide():
    a = Annonce.model_validate(BONNE)
    assert a.prix == 24000 and a.publiee_le.isoformat() == "2026-09-13" and a.photos[0].largeur == 400


@pytest.mark.parametrize("modifs, champ", [
    ({"prix": 0}, "prix"),
    ({"prix": -500}, "prix"),
    ({"prix": None}, "prix"),
    ({"isbn": "9782368025209"}, "isbn"),            # clé de contrôle fausse
    ({"isbn": "12345"}, "isbn"),
    ({"etat": "excellent"}, "etat"),
    ({"titre": "   "}, "titre"),
    ({"id": "livre-1"}, "id"),
    ({"publiee_le": "pas une date"}, "publiee_le"),
    ({"photos": []}, "photos"),
    ({"devise": "EUR"}, "devise"),
])
def test_annonce_invalide(modifs, champ):
    with pytest.raises(ValidationError) as e:
        Annonce.model_validate(variante(**modifs))
    assert champ in {str(err["loc"][0]) for err in e.value.errors()}


def test_champ_inconnu_refuse():
    with pytest.raises(ValidationError):
        Annonce.model_validate(variante(prix_promo=1000))


def test_etat_tolere_la_casse():
    assert Annonce.model_validate(variante(etat=" Neuf ")).etat == "neuf"


def test_isbn13():
    assert isbn13_valide("9782368025208") and not isbn13_valide("9782368025201") and not isbn13_valide("97823680252AB")


def test_jeton_16_hexa():
    ok = {"chemin": "/annonces/", "jeton": "8133aec2ff789bac", "jour": "2026-11-30"}
    assert Controle.model_validate(ok).source == "meta-html"
    for mauvais in ("8133AEC2FF789BAC", "8133aec2", "zzzzzzzzzzzzzzzz"):
        with pytest.raises(ValidationError):
            Controle.model_validate({**ok, "jeton": mauvais})


def test_partenaire():
    p = Partenaire.model_validate({"id": "P02", "slug": "bouquinerie-nde", "url": "http://h/p", "nom": "B", "ville": "Yaoundé",
                                   "depuis": "2026-09-06", "nb_annonces_affiche": 15,
                                   "photos": [{"url": "http://h/v-400.jpg", "largeur": 400, "origine": "ville", "legende": "x"}]})
    assert p.photos[0].legende == "x"
