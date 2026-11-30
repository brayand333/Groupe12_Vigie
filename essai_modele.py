from pydantic import ValidationError

from vigie.analyse import extraire_fiche
from vigie.modeles import Annonce

with open("tests/pages/fiche_a0001.html", encoding="utf-8") as f:
    brut = extraire_fiche(f.read(), "http://127.0.0.1:8000/annonce/les-rives-du-wouri-a0001")

print("Extrait :", brut)
print("Valide  :", Annonce(**brut))

for champ, valeur in (("isbn", "9782612226499"), ("prix", 0), ("etat", "abîmé"), ("jeton", None)):
    try:
        Annonce(**{**brut, champ: valeur})
        print("ACCEPTÉ (anormal) :", champ, valeur)
    except ValidationError as e:
        print("Rejeté :", champ, "=", valeur, "->", e.errors()[0]["msg"])