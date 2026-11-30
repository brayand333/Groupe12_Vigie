"""Mission 6 : la Vigie en une seule commande.

    python -m vigie                 collecte -> captures -> images -> lecture -> rapport
    python -m vigie --commons       + images libres de Wikimedia Commons (Mission 4)
    python -m vigie --sans captures images   saute des étapes (essai)

Chaque étape tourne dans un processus séparé (Scrapy ne peut pas redémarrer son moteur dans le même processus) ;
sa sortie est gardée dans data/journaux/execution-N.log. Une étape en échec est journalisée dans la table
`etapes` et n'interrompt pas les suivantes. Le rapport (HTML + Markdown) est toujours produit, erreurs comprises.
Une seconde exécution le même jour ne crée pas de doublons : chaque étape met à jour ses lignes (upsert).
"""
import argparse
import sqlite3
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

ETAPES = (
    ("collecte", ["-m", "vigie.annonces"]),          # Mission 2 : Scrapy
    ("captures", ["-m", "vigie.navigateur"]),        # Mission 3 : Playwright + API partenaire
    ("images", ["-m", "vigie.images"]),              # Mission 4 : téléchargements
    ("lecture", ["-m", "vigie.lecture"]),            # Mission 5 : OCR et suspicions
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS executions(
  id INTEGER PRIMARY KEY AUTOINCREMENT, debut TEXT NOT NULL, fin TEXT, statut TEXT
);
CREATE TABLE IF NOT EXISTS etapes(
  execution INTEGER NOT NULL, etape TEXT NOT NULL, debut TEXT NOT NULL, duree_s REAL NOT NULL,
  statut TEXT NOT NULL, code INTEGER, message TEXT, PRIMARY KEY(execution, etape)
);
"""


def maintenant():
    return datetime.now().isoformat(timespec="seconds")


def lancer_etape(nom, commande, journal_fichier, delai=None):
    """Lance une étape ; renvoie (statut, code, message, durée). Ne lève jamais d'exception."""
    t0 = time.perf_counter()
    try:
        with open(journal_fichier, "a", encoding="utf-8") as log:
            log.write(f"\n===== {nom} {maintenant()} : {' '.join(commande)}\n")
            log.flush()
            r = subprocess.run(commande, stdout=log, stderr=subprocess.STDOUT, timeout=delai)
        code = r.returncode
        statut = "ok" if code == 0 else "echec"
        message = "" if code == 0 else derniere_ligne(journal_fichier)
    except subprocess.TimeoutExpired:
        statut, code, message = "echec", None, f"délai dépassé ({delai} s)"
    except Exception as e:                           # commande introuvable, disque plein…
        statut, code, message = "echec", None, f"{type(e).__name__} : {e}"
    return statut, code, message, time.perf_counter() - t0


def derniere_ligne(fichier):
    lignes = [l.strip() for l in Path(fichier).read_text(encoding="utf-8", errors="replace").splitlines() if l.strip()]
    return lignes[-1][:300] if lignes else ""


def executer(base_donnees, etapes, dossier_journaux="data/journaux", dossier_rapports="data/rapports",
             lancer=lancer_etape):
    """Enchaîne les étapes, enregistre leur résultat, produit le rapport. Renvoie (id, chemins du rapport)."""
    Path(base_donnees).parent.mkdir(parents=True, exist_ok=True)
    Path(dossier_journaux).mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(base_donnees)
    c.executescript(SCHEMA)
    with c:
        execution = c.execute("INSERT INTO executions(debut) VALUES(?)", (maintenant(),)).lastrowid
    journal_fichier = Path(dossier_journaux) / f"execution-{execution}.log"
    for nom, commande in etapes:
        debut = maintenant()
        statut, code, message, duree = lancer(nom, commande, journal_fichier)
        print(f"[{nom}] {statut} en {duree:.1f} s" + (f" : {message}" if message else ""))
        with c:
            c.execute("INSERT OR REPLACE INTO etapes VALUES(?,?,?,?,?,?,?)",
                      (execution, nom, debut, duree, statut, code, message))

    # Rapport : dans ce processus, après toutes les étapes, même si certaines ont échoué.
    from vigie.rapport import donnees, produire
    t0, debut = time.perf_counter(), maintenant()
    try:
        chemins = produire.ecrire(donnees.lire(c, execution), dossier_rapports)
        statut, message = "ok", str(chemins[0])
    except Exception as e:
        chemins, statut, message = None, "echec", f"{type(e).__name__} : {e}"
    with c:
        c.execute("INSERT OR REPLACE INTO etapes VALUES(?,?,?,?,?,?,?)",
                  (execution, "rapport", debut, time.perf_counter() - t0, statut, None, message))
        echecs = c.execute("SELECT COUNT(*) FROM etapes WHERE execution=? AND statut!='ok'", (execution,)).fetchone()[0]
        c.execute("UPDATE executions SET fin=?, statut=? WHERE id=?",
                  (maintenant(), "ok" if echecs == 0 else f"{echecs} étape(s) en échec", execution))
    if chemins:                                       # réécrit le rapport avec la ligne « rapport » et le statut final
        chemins = produire.ecrire(donnees.lire(c, execution), dossier_rapports)
    c.close()
    return execution, chemins


def main():
    from vigie.commun import charger
    p = argparse.ArgumentParser(description="Mission 6 : exécution complète de la Vigie")
    p.add_argument("--commons", action="store_true", help="télécharger aussi les images de Wikimedia Commons")
    p.add_argument("--sans", nargs="*", default=[], choices=[n for n, _ in ETAPES], help="étapes à sauter")
    a = p.parse_args()
    cfg = charger()
    etapes = []
    for nom, args in ETAPES:
        if nom in a.sans:
            continue
        if nom == "images" and a.commons:
            args = args + ["--commons"]
        etapes.append((nom, [sys.executable, *args]))
    execution, chemins = executer(cfg.base_donnees, etapes)
    print(f"Exécution {execution} terminée. Rapport : {chemins[0] if chemins else 'non produit'}")


if __name__ == "__main__":
    main()
