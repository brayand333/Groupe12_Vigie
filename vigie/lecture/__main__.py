"""Mission 5 : lecture des captures.

  python -m vigie.lecture                         lit les captures, compare les prix, signale les suspectes
  python -m vigie.lecture --reference reference.csv   + taux de prix correctement lus sur l'échantillon
  python -m vigie.lecture --modele-reference reference_a_remplir.csv   prépare 30 annonces à relever à la main
  python -m vigie.lecture --pretraitement binarise   choisit le prétraitement (volet IA)

Prérequis : Missions 2 et 3 exécutées (tables annonces et captures), Tesseract installé. Les empreintes
perceptuelles de la Mission 4 (images_telechargees.hash_perceptuel) servent à repérer les photos réutilisées.
"""
import argparse
import sqlite3

from vigie.commun import charger

from . import ocr
from .verification import lire_reference, modele_reference, signaler_photos, taux_lecture, verifier_prix


def main():
    p = argparse.ArgumentParser(description="Mission 5 : lecture des captures")
    p.add_argument("--pretraitement", choices=ocr.PRETRAITEMENTS, default=ocr.PRETRAITEMENT_DEFAUT)
    p.add_argument("--reference", help="reference.csv rempli à la main : calcule le taux de lecture")
    p.add_argument("--modele-reference", metavar="FICHIER", help="écrit le modèle de reference.csv à remplir")
    p.add_argument("--n", type=int, default=30, help="taille de l'échantillon du modèle (au moins 30)")
    a = p.parse_args()

    cfg = charger()
    c = sqlite3.connect(cfg.base_donnees)
    try:
        if a.modele_reference:
            n = modele_reference(c, a.modele_reference, a.n)
            print(f"{n} annonces écrites dans {a.modele_reference} : remplir la colonne prix_affiche en "
                  f"regardant chaque capture, puis renommer le fichier reference.csv.")
            return

        print("=== Prix affichés (Tesseract, prétraitement", a.pretraitement + ")")
        for etat, n in sorted(verifier_prix(c, pretraitement=a.pretraitement).items()):
            print(f"{etat} : {n}")
        print("\n=== Photos presque identiques (empreinte perceptuelle)")
        for cle, n in signaler_photos(c).items():
            print(f"{cle} : {n}")
        print("\n=== Annonces suspectes")
        for annonce, typ, detail in c.execute("SELECT annonce, type, detail FROM suspicions ORDER BY annonce, type"):
            print(f"{annonce} [{typ}] {detail}")

        if a.reference:
            t = taux_lecture(c, lire_reference(a.reference))
            print(f"\n=== Taux de lecture sur {a.reference}")
            print(f"{t['justes']} justes sur {t['evalues']} évaluées ({t['echantillon']} relevées) : taux {t['taux']}")
            for e in t["erreurs"]:
                print(f"  {e['annonce']} : relevé {e['reference']}, lu {e['lu']}")
            if t["absents"]:
                print("  sans vérification en base :", ", ".join(t["absents"]))
    finally:
        c.close()


if __name__ == "__main__":
    main()
