"""Mission 3 : python -m vigie.navigateur [--limite N] [--sans-statistiques]

Capture chaque fiche d'annonce collectée en Mission 2 (table annonces), comme un acheteur, puis rejoue l'API
du tableau de bord partenaire. Avant chaque fiche : robots.txt vérifié et délai de politesse respecté (même
règle que le reste de la Vigie). Une fiche en échec est journalisée et n'arrête pas les suivantes.
"""
import argparse
import time

from vigie.annonces.base import Base
from vigie.commun import ClientSync, Journal, charger, regles

from .captures import capturer_annonce


def capturer_tout(limite=None):
    cfg = charger()
    regle = regles(cfg)["wouri"]
    journal = Journal(cfg.base_donnees)
    base = Base(cfg.base_donnees)
    client = ClientSync(regle, journal)
    bilan = {"capturees": 0, "interdites": 0, "erreurs": 0}
    try:
        client.assurer_robots()                       # robots.txt lu avant la première fiche
        annonces = base.c.execute("SELECT id, url FROM annonces ORDER BY id").fetchall()[:limite]
        for i, (annonce, url) in enumerate(annonces, 1):
            if not client.politesse.autorise(url):
                bilan["interdites"] += 1
                continue
            time.sleep(client.politesse.reserver())   # Crawl-delay / délai minimal entre deux fiches
            try:
                capturer_annonce(url, annonce, base)
                bilan["capturees"] += 1
                print(f"[{i}/{len(annonces)}] {annonce} capturée")
            except Exception as e:                    # une fiche en échec n'interrompt pas les autres
                bilan["erreurs"] += 1
                print(f"[{i}/{len(annonces)}] {annonce} ERREUR {type(e).__name__} : {e}")
    finally:
        client.close()
        base.fermer()
        journal.connexion.close()
    return bilan


def main():
    p = argparse.ArgumentParser(description="Mission 3 : captures des fiches et statistiques partenaires")
    p.add_argument("--limite", type=int, help="nombre maximal de fiches (essai)")
    p.add_argument("--sans-statistiques", action="store_true", help="ne pas rejouer l'API partenaire")
    a = p.parse_args()
    print(capturer_tout(a.limite))
    if not a.sans_statistiques:
        from .partenaires import collecter_statistiques
        collecter_statistiques()


if __name__ == "__main__":
    main()
