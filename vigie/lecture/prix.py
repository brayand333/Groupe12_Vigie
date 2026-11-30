"""Extraction des prix dans le texte rendu par l'OCR (fonctions pures, testées sans Tesseract).

Une capture d'annonce peut contenir deux prix :
  - le prix de la fiche, écrit dans le HTML : « Prix : 4 500 FCFA » (c'est le prix saisi par le partenaire) ;
  - le prix promotionnel du bandeau, dessiné dans un canvas ou incrusté dans la photo (absent du HTML).
L'acheteur retient le prix du bandeau quand il existe : c'est donc lui, le « prix affiché ». Si l'on ne lisait
que la ligne « Prix : », l'OCR retrouverait toujours le prix saisi et ne détecterait jamais aucun écart.
"""
import re
from collections import Counter
from dataclasses import dataclass

# Confusions classiques de l'OCR dans un nombre : O -> 0, l/I/| -> 1, S -> 5, B -> 8
_CONFUSIONS = str.maketrans({"O": "0", "o": "0", "l": "1", "I": "1", "|": "1", "S": "5", "B": "8"})
# Montant : 1 à 3 chiffres puis des groupes de 3 séparés par une espace, un point ou une virgule (4 500, 4.500,
# 4 500 avec espace insécable), ou un bloc de chiffres collés (4500). Suivi d'une devise.
_MONTANT = re.compile(
    r"(?<![\w.,])(?P<nombre>[0-9OolIS|B]{1,3}(?:[   .,'][0-9OolIS|B]{3})+|[0-9OolIS|B]{2,7})"
    r"\s*(?:,-|,00)?\s*(?P<devise>F\s?CFA|FCFA|CFA|XAF|FRS?\b|F\b)",
    re.IGNORECASE,
)
_ETIQUETTE_FICHE = re.compile(r"\bprix\s*[:.]", re.IGNORECASE)
PRIX_MIN, PRIX_MAX = 100, 1_000_000           # un livre d'occasion : hors de cette plage, c'est une erreur de lecture


@dataclass
class Candidat:
    montant: int
    ligne: str
    fiche: bool          # True : ligne « Prix : … » de la fiche ; False : bandeau / image


def montant(texte):
    """« 4 500 », « 4.5OO » (OCR) -> 4500 ; None si ce n'est pas un nombre plausible."""
    chiffres = re.sub(r"\D", "", texte.translate(_CONFUSIONS))
    if not chiffres:
        return None
    n = int(chiffres)
    return n if PRIX_MIN <= n <= PRIX_MAX else None


def candidats(texte_ocr):
    """Tous les montants suivis d'une devise, ligne par ligne."""
    sortie = []
    for ligne in texte_ocr.splitlines():
        for m in _MONTANT.finditer(ligne):
            n = montant(m.group("nombre"))
            if n is not None:
                sortie.append(Candidat(n, ligne.strip(), bool(_ETIQUETTE_FICHE.search(ligne[:m.start()]))))
    return sortie


_JETON_VISUEL = re.compile(r"visuel\W*([0-9A-FOIlGS]{8})\b", re.IGNORECASE)
_HEX = str.maketrans({"O": "0", "I": "1", "L": "1", "G": "6", "S": "5"})


def jeton_visuel(texte_ocr):
    """Jeton qui n'existe que dans le rendu (« Contrôle visuel : 09417D05 ») : 8 caractères hexadécimaux.

    Repli quand la lecture ciblée (ocr.lire_jeton) échoue. Confusions constatées sur les vraies captures :
    O pour 0, I/l pour 1, G pour 6, S pour 5 ; ces lettres n'existent pas en hexadécimal, on les corrige."""
    for m in _JETON_VISUEL.finditer(texte_ocr):
        jeton = m.group(1).upper().translate(_HEX)
        if re.fullmatch(r"[0-9A-F]{8}", jeton):
            return jeton
    return None


def prix_affiche(texte_ocr):
    """(prix lu, origine) : le prix du bandeau s'il y en a un, sinon celui de la fiche, sinon (None, None).

    Le texte peut venir de plusieurs lectures (prétraitement « combine ») : on retient le montant promotionnel lu
    le plus souvent ; à égalité (ex. ancien prix barré et nouveau prix), le plus petit, celui qu'une promotion
    met en avant."""
    c = candidats(texte_ocr)
    promo = Counter(x.montant for x in c if not x.fiche)
    if promo:
        return min(promo, key=lambda m: (-promo[m], m)), "bandeau"
    fiche = [x.montant for x in c if x.fiche]
    if fiche:
        return fiche[0], "fiche"
    return None, None
