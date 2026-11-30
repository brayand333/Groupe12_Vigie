"""Appel de Tesseract sur une capture, après un prétraitement facultatif.

Tesseract est un programme externe : il doit être installé sur la machine (Ubuntu / WSL :
`sudo apt install tesseract-ocr tesseract-ocr-fra` ; Windows : installeur UB Mannheim). Son chemin peut être
forcé par la variable VIGIE_TESSERACT. On l'appelle en ligne de commande (pas de dépendance pytesseract).

Prétraitements disponibles (le volet IA compare leur taux de lecture sur reference.csv) :
  brut                 la capture telle quelle
  agrandi              agrandie 2 fois (Tesseract lit mieux les caractères d'au moins 20 à 30 px de haut)
  binarise             niveaux de gris puis noir et blanc (seuil d'Otsu) : supprime les fonds colorés
  agrandi_binarise     les deux
  contraste_local      agrandie, puis chaque pixel comparé à la moyenne de son voisinage (25 px) : fait
                       ressortir un texte posé sur une photo, foncé ou clair, que Tesseract ignore sinon
  combine              agrandi_binarise + contraste_local, textes mis bout à bout (défaut)

Constat du test fonctionnel : sur une capture, Tesseract traite la zone de la photo comme une image et n'y lit
rien ; une promotion incrustée dans la photo était donc manquée par tous les prétraitements globaux.
contraste_local la lit, mais rate parfois un bandeau uni que agrandi_binarise lit bien : on combine les deux.
"""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

PRETRAITEMENTS = ("brut", "agrandi", "binarise", "agrandi_binarise", "contraste_local", "combine")
COMBINAISON = ("agrandi_binarise", "contraste_local")
PRETRAITEMENT_DEFAUT = "combine"             # à confirmer par le tableau du volet IA (reference.csv)
RAYON_LOCAL, SEUIL_LOCAL = 25, 30
CHEMINS_WINDOWS = (r"C:\Program Files\Tesseract-OCR\tesseract.exe",
                   r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe")


class TesseractAbsent(RuntimeError):
    pass


def trouver_tesseract():
    chemin = os.environ.get("VIGIE_TESSERACT") or shutil.which("tesseract")
    if not chemin:
        chemin = next((c for c in CHEMINS_WINDOWS if Path(c).exists()), None)
    if not chemin:
        raise TesseractAbsent("Tesseract introuvable : l'installer ou indiquer son chemin dans VIGIE_TESSERACT")
    return chemin


def seuil_otsu(histogramme):
    """Seuil qui sépare au mieux les pixels clairs et foncés (méthode d'Otsu)."""
    total = sum(histogramme)
    somme = sum(i * h for i, h in enumerate(histogramme))
    somme_fond = poids_fond = 0
    meilleur, seuil = -1.0, 127
    for i, h in enumerate(histogramme):
        poids_fond += h
        if poids_fond == 0:
            continue
        poids_objet = total - poids_fond
        if poids_objet == 0:
            break
        somme_fond += i * h
        m_fond, m_objet = somme_fond / poids_fond, (somme - somme_fond) / poids_objet
        variance = poids_fond * poids_objet * (m_fond - m_objet) ** 2
        if variance > meilleur:
            meilleur, seuil = variance, i
    return seuil


def pretraiter(chemin, mode, dossier):
    """Écrit l'image prétraitée dans `dossier` et renvoie son chemin (la capture d'origine n'est pas modifiée)."""
    if mode not in PRETRAITEMENTS:
        raise ValueError(f"prétraitement inconnu : {mode}")
    if mode == "brut":
        return Path(chemin)
    # Pillow n'est nécessaire que pour les prétraitements
    from PIL import Image, ImageChops, ImageFilter
    with Image.open(chemin) as im:
        im = im.convert("L")
        if mode == "contraste_local":
            flou = im.filter(ImageFilter.BoxBlur(RAYON_LOCAL))
            im = ImageChops.difference(im, flou).point(lambda p: 0 if p > SEUIL_LOCAL else 255)
        if "agrandi" in mode or mode == "contraste_local":
            im = im.resize((im.width * 2, im.height * 2), Image.LANCZOS)
        if "binarise" in mode:
            s = seuil_otsu(im.histogram())
            im = im.point(lambda p: 255 if p > s else 0)
        sortie = Path(dossier) / f"{Path(chemin).stem}_{mode}.png"
        im.save(sortie)
    return sortie


def lire_texte(chemin, mode=PRETRAITEMENT_DEFAUT, langue="fra", psm=11, delai=60):
    """Texte lu par Tesseract. psm 11 : texte épars, adapté à une page avec photo, bandeau et blocs de texte."""
    if mode == "combine":
        return "\n".join(lire_texte(chemin, m, langue, psm, delai) for m in COMBINAISON)
    exe = trouver_tesseract()
    with tempfile.TemporaryDirectory() as tmp:
        image = pretraiter(chemin, mode, tmp)
        r = subprocess.run([exe, str(image), "stdout", "-l", langue, "--psm", str(psm)],
                           capture_output=True, timeout=delai)
    if r.returncode != 0:
        raise RuntimeError(f"Tesseract a échoué ({r.returncode}) : {r.stderr.decode(errors='replace')[:200]}")
    return r.stdout.decode("utf-8", errors="replace")


BANDE_JETON, ECHELLE_JETON = 60, 3     # le jeton visuel est sur la dernière ligne du bloc capturé


def lire_jeton(chemin, delai=30):
    """Lecture ciblée du jeton « Contrôle visuel : XXXXXXXX » : bande du bas de la capture agrandie 3 fois,
    une seule ligne (--psm 7), caractères limités à l'hexadécimal et au libellé. Sur les vraies captures, elle
    corrige les confusions de la lecture générale (G/6, S/5, 0/G). None si elle ne trouve pas 8 caractères."""
    import re
    from PIL import Image
    exe = trouver_tesseract()
    with tempfile.TemporaryDirectory() as tmp, Image.open(chemin) as im:
        g = im.convert("L")
        bande = g.crop((0, max(0, g.height - BANDE_JETON), g.width, g.height))
        bande = bande.resize((bande.width * ECHELLE_JETON, bande.height * ECHELLE_JETON), Image.LANCZOS)
        sortie = Path(tmp) / "jeton.png"
        bande.save(sortie)
        r = subprocess.run([exe, str(sortie), "stdout", "--psm", "7", "-c",
                            "tessedit_char_whitelist=0123456789ABCDEF :Contrôlevisu"],
                           capture_output=True, timeout=delai)
    texte = r.stdout.decode("utf-8", errors="replace")
    if ":" not in texte:
        return None
    fin = texte.rsplit(":", 1)[-1].replace(" ", "").strip()
    return fin if re.fullmatch(r"[0-9A-F]{8}", fin) else None
