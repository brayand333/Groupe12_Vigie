"""Mission 5 : comparaison prix lu / prix saisi, photos presque identiques, taux de lecture sur reference.csv.

Tables créées ici :
  verifications(annonce, prix_saisi, prix_lu, ecart, statut, ...)   une ligne par annonce (pas de doublon)
  suspicions(annonce, type, detail, date)                            les annonces à signaler à la modération
  photos_similaires(annonce_a, url_a, annonce_b, url_b, distance)
Statuts : conforme, ecart (prix lu ≠ prix saisi), illisible (aucun prix lu), sans_capture (fichier absent).
"""
import csv
from datetime import datetime, timezone
from pathlib import Path

from datetime import date
from urllib.parse import urlsplit

from . import ocr
from .prix import jeton_visuel, prix_affiche

SEUIL_HAMMING = 6          # empreinte de 64 bits : au plus 6 bits différents = photos presque identiques

SCHEMA = """
CREATE TABLE IF NOT EXISTS verifications(
  annonce TEXT PRIMARY KEY, prix_saisi INTEGER, prix_lu INTEGER, ecart INTEGER, statut TEXT NOT NULL,
  origine TEXT, capture TEXT, pretraitement TEXT, texte_ocr TEXT, date TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS controles(
  chemin TEXT NOT NULL, jeton TEXT NOT NULL, jour TEXT NOT NULL, source TEXT NOT NULL,
  PRIMARY KEY(chemin, jour, source)
);
CREATE TABLE IF NOT EXISTS suspicions(
  annonce TEXT NOT NULL, type TEXT NOT NULL, detail TEXT, date TEXT NOT NULL,
  PRIMARY KEY(annonce, type)
);
CREATE TABLE IF NOT EXISTS photos_similaires(
  annonce_a TEXT NOT NULL, url_a TEXT NOT NULL, annonce_b TEXT NOT NULL, url_b TEXT NOT NULL,
  distance INTEGER NOT NULL, PRIMARY KEY(url_a, url_b)
);
"""


def maintenant():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def jour_local(horodatage):
    """Jour (heure locale, comme le site) de la capture : le jeton dépend de la date de l'affichage."""
    try:
        return datetime.fromisoformat(horodatage).astimezone().date().isoformat()
    except (TypeError, ValueError):
        return date.today().isoformat()


def preparer(c):
    c.executescript(SCHEMA)
    c.commit()


def statut(prix_saisi, prix_lu):
    if prix_lu is None:
        return "illisible", None
    ecart = prix_lu - prix_saisi
    return ("conforme" if ecart == 0 else "ecart"), ecart


# ---------------------------------------------------------------------------
# Prix
# ---------------------------------------------------------------------------

def verifier_prix(c, lire=ocr.lire_texte, pretraitement=ocr.PRETRAITEMENT_DEFAUT, journaliser=print,
                  lire_jeton=ocr.lire_jeton):
    """Lit chaque capture et enregistre le résultat. `lire` est remplaçable (tests sans Tesseract).

    Une capture illisible ou absente est enregistrée avec son statut : elle n'arrête pas le traitement."""
    preparer(c)
    lignes = c.execute("""
        SELECT a.id, a.prix, a.url,
               (SELECT chemin FROM captures k WHERE k.annonce = a.id ORDER BY date DESC LIMIT 1),
               (SELECT date FROM captures k WHERE k.annonce = a.id ORDER BY date DESC LIMIT 1)
        FROM annonces a ORDER BY a.id""").fetchall()
    bilan = {}
    for annonce, prix_saisi, url, capture, date_capture in lignes:
        texte, prix_lu, origine = None, None, None
        if not capture or not Path(capture).exists():
            etat, ecart = "sans_capture", None
        else:
            try:
                texte = lire(capture, pretraitement)
                prix_lu, origine = prix_affiche(texte)
                etat, ecart = statut(prix_saisi, prix_lu)
            except Exception as e:                     # Tesseract absent, image corrompue… : on continue
                journaliser(f"[lecture] {annonce} : {type(e).__name__} : {e}")
                etat, ecart = "illisible", None
        bilan[etat] = bilan.get(etat, 0) + 1
        jeton = None
        if texte is not None:
            try:
                jeton = lire_jeton(capture)            # lecture ciblée de la dernière ligne (la plus fiable)
            except Exception:
                jeton = None
            jeton = jeton or jeton_visuel(texte)       # repli : texte de la lecture générale, corrigé
        if jeton:
            bilan["jetons visuels"] = bilan.get("jetons visuels", 0) + 1
        with c:
            if jeton:   # jeton présent seulement dans le rendu : vérifié à la soutenance (table controles)
                jour = jour_local(date_capture)
                c.execute("INSERT OR REPLACE INTO controles(chemin, jeton, jour, source) VALUES(?,?,?,'canvas')",
                          (urlsplit(url).path if url else annonce, jeton, jour))
            c.execute("""INSERT INTO verifications VALUES(?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(annonce) DO UPDATE SET prix_saisi=excluded.prix_saisi, prix_lu=excluded.prix_lu,
                  ecart=excluded.ecart, statut=excluded.statut, origine=excluded.origine, capture=excluded.capture,
                  pretraitement=excluded.pretraitement, texte_ocr=excluded.texte_ocr, date=excluded.date""",
                      (annonce, prix_saisi, prix_lu, ecart, etat, origine, capture, pretraitement, texte,
                       maintenant()))
            if etat == "ecart":
                c.execute("INSERT OR REPLACE INTO suspicions VALUES(?,?,?,?)",
                          (annonce, "prix", f"prix saisi {prix_saisi}, prix affiché {prix_lu} ({ecart:+})",
                           maintenant()))
            else:                                       # l'écart a pu être corrigé depuis la dernière exécution
                c.execute("DELETE FROM suspicions WHERE annonce=? AND type='prix'", (annonce,))
    return bilan


# ---------------------------------------------------------------------------
# Photos presque identiques (empreinte perceptuelle de la Mission 4)
# ---------------------------------------------------------------------------

def distance(h1, h2):
    """Nombre de bits différents entre deux empreintes hexadécimales de même longueur."""
    if not h1 or not h2 or len(h1) != len(h2):
        return None
    return bin(int(h1, 16) ^ int(h2, 16)).count("1")


def photos_similaires(empreintes, seuil=SEUIL_HAMMING):
    """`empreintes` : (annonce, url, hash). Paires de photos d'annonces DIFFÉRENTES à distance <= seuil.

    Les tailles 400/800/1200 d'une même photo appartiennent à la même annonce : elles ne sont pas comparées."""
    e = [x for x in empreintes if x[2]]
    paires = []
    for i in range(len(e)):
        for j in range(i + 1, len(e)):
            (a1, u1, h1), (a2, u2, h2) = e[i], e[j]
            if a1 == a2:
                continue
            d = distance(h1, h2)
            if d is not None and d <= seuil:
                paires.append((a1, u1, a2, u2, d) if (a1, u1) < (a2, u2) else (a2, u2, a1, u1, d))
    return sorted(set(paires))


def signaler_photos(c, seuil=SEUIL_HAMMING):
    preparer(c)
    try:
        empreintes = c.execute("SELECT annonce, url, hash_perceptuel FROM images_telechargees "
                               "WHERE hash_perceptuel IS NOT NULL").fetchall()
    except Exception:                                   # table absente : la Mission 4 n'a pas tourné
        empreintes = []
    paires = photos_similaires(empreintes, seuil)
    with c:
        c.execute("DELETE FROM photos_similaires")
        c.execute("DELETE FROM suspicions WHERE type='photo'")
        c.executemany("INSERT OR REPLACE INTO photos_similaires VALUES(?,?,?,?,?)", paires)
        for a1, u1, a2, u2, d in paires:
            for moi, autre in ((a1, a2), (a2, a1)):
                c.execute("INSERT OR REPLACE INTO suspicions VALUES(?,?,?,?)",
                          (moi, "photo", f"photo presque identique à celle de {autre} (distance {d})",
                           maintenant()))
    return {"photos comparees": len(empreintes), "paires similaires": len(paires)}


# ---------------------------------------------------------------------------
# Échantillon de référence (reference.csv), relevé À LA MAIN par le groupe
# ---------------------------------------------------------------------------

COLONNES_REFERENCE = ("annonce", "prix_affiche", "releve_par", "date", "capture", "remarque")


def modele_reference(c, sortie, n=30):
    """Prépare le fichier à remplir : n annonces, d'abord toutes celles qui ont un bandeau (cas difficiles),
    puis les autres. La colonne prix_affiche est VIDE : un membre la remplit en regardant la capture."""
    lignes = c.execute("""
        SELECT a.id, (SELECT chemin FROM captures k WHERE k.annonce=a.id ORDER BY date DESC LIMIT 1)
        FROM annonces a ORDER BY a.bandeau DESC, a.id""").fetchall()
    choisies = [l for l in lignes if l[1]][:n]
    with open(sortie, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(COLONNES_REFERENCE)
        for annonce, capture in choisies:
            w.writerow([annonce, "", "", "", capture, ""])
    return len(choisies)


def lire_reference(chemin):
    """{annonce: prix affiché relevé à la main} ; les lignes non remplies sont ignorées."""
    ref = {}
    with open(chemin, newline="", encoding="utf-8-sig") as f:
        for ligne in csv.DictReader(f):
            brut = (ligne.get("prix_affiche") or "").replace(" ", "").replace(" ", "")
            if ligne.get("annonce") and brut.isdigit():
                ref[ligne["annonce"].strip()] = int(brut)
    return ref


def taux_lecture(c, reference):
    """Taux de prix correctement lus par l'OCR sur l'échantillon, et la liste des erreurs."""
    lus = dict(c.execute("SELECT annonce, prix_lu FROM verifications").fetchall())
    evalues = [(a, p, lus.get(a)) for a, p in sorted(reference.items()) if a in lus]
    justes = sum(1 for _, p, l in evalues if l == p)
    return {
        "echantillon": len(reference),
        "evalues": len(evalues),
        "justes": justes,
        "taux": round(justes / len(evalues), 3) if evalues else None,
        "erreurs": [{"annonce": a, "reference": p, "lu": l} for a, p, l in evalues if l != p],
        "absents": sorted(set(reference) - set(lus)),
    }
