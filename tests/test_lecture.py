"""Mission 5 : tests de la lecture des captures, sans le site.

Les tests de prix, de comparaison, d'empreintes et de reference.csv n'ont besoin ni de Tesseract ni d'images.
Le test OCR fabrique une capture semblable à une fiche (photo + bandeau promotionnel + ligne « Prix : ») et la
fait lire par le vrai Tesseract ; il est ignoré si Tesseract ou Pillow manque sur la machine.
"""
import csv
import sqlite3

import pytest

from vigie.lecture import ocr
from vigie.lecture.prix import candidats, jeton_visuel, montant, prix_affiche
from vigie.lecture.verification import (distance, lire_reference, modele_reference, photos_similaires, preparer,
                                        signaler_photos, taux_lecture, verifier_prix)


# ---- extraction du prix ------------------------------------------------------
def test_montants_et_confusions_ocr():
    assert montant("4 500") == 4500
    assert montant("4.5OO") == 4500            # O lu à la place de 0
    assert montant("l2 000") == 12000          # l lu à la place de 1
    assert montant("12") is None               # hors de la plage d'un prix de livre


def test_le_bandeau_prime_sur_la_ligne_prix():
    texte = "La pirogue de l'harmattan\nPROMO 3 900 FCFA\nPrix : 4 500 FCFA\nISBN 9782788392720\n2026-11-08"
    assert prix_affiche(texte) == (3900, "bandeau")


def test_sans_bandeau_on_lit_la_fiche():
    assert prix_affiche("Prix : 24 000 FCFA\nÉtat : usé") == (24000, "fiche")


def test_isbn_date_et_reference_ne_sont_pas_des_prix():
    assert candidats("ISBN 9782788392720\nPubliée le 2026-11-08\nRéférence A0156") == []
    assert prix_affiche("aucun prix ici") == (None, None)


def test_devises_variees_et_prix_barre():
    assert prix_affiche("Prix : 5 000 F CFA") == (5000, "fiche")
    assert prix_affiche("Prix : 5000 XAF") == (5000, "fiche")
    # ancien prix barré et prix promotionnel dans le bandeau : la promotion met en avant le plus petit
    assert prix_affiche("6 000 FCFA  -> 4 200 FCFA\nPrix : 6 000 FCFA") == (4200, "bandeau")


# ---- comparaison et base -----------------------------------------------------
def base(tmp_path, annonces, captures=()):
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE annonces(id TEXT PRIMARY KEY, prix INTEGER, bandeau INTEGER, url TEXT)")
    c.execute("CREATE TABLE captures(annonce TEXT, chemin TEXT, sha256 TEXT, date TEXT, url TEXT, navigateur TEXT)")
    c.executemany("INSERT INTO annonces VALUES(?,?,?,?)",
                  [(a, p, b, f"http://127.0.0.1:8000/annonce/livre-{a.lower()}") for a, p, b in annonces])
    for annonce in captures:
        f = tmp_path / f"{annonce}.png"
        f.write_bytes(b"png")
        c.execute("INSERT INTO captures VALUES(?,?,?,?,?,?)", (annonce, str(f), "x", "2026-11-30", "u", "chromium"))
    return c


def test_verifications_statuts_et_suspicions(tmp_path):
    c = base(tmp_path, [("A1", 4500, 1), ("A2", 2000, 0), ("A3", 3000, 0), ("A4", 1000, 0)],
             captures=("A1", "A2", "A3"))
    textes = {"A1": "PROMO 3 900 FCFA\nPrix : 4 500 FCFA", "A2": "Prix : 2 000 FCFA", "A3": "flou"}
    lire = lambda chemin, mode: textes[chemin.rsplit("/", 1)[-1].rsplit("\\", 1)[-1][:-4]]
    bilan = verifier_prix(c, lire=lire)
    assert bilan == {"ecart": 1, "conforme": 1, "illisible": 1, "sans_capture": 1}
    rows = dict((r[0], r[1:]) for r in c.execute("SELECT annonce, prix_saisi, prix_lu, ecart, statut FROM verifications"))
    assert rows["A1"] == (4500, 3900, -600, "ecart")
    assert rows["A2"] == (2000, 2000, 0, "conforme")
    assert c.execute("SELECT annonce, type FROM suspicions").fetchall() == [("A1", "prix")]


def test_jeton_visuel_lu_et_corrige():
    # texte réellement rendu par Tesseract sur une capture du site (A0005) : « O » lu à la place de « 0 »
    assert jeton_visuel("Dos marqué.\n\nContrôle visuel\n\n36FCBOFB\n") == "36FCB0FB"
    assert jeton_visuel("Contrôle visuel : 09417D05") == "09417D05"
    assert jeton_visuel("Contrôle visuel\n\nflou") is None
    # confusions G/6 et S/5 relevées sur les captures A0017 et A0029 du site
    assert jeton_visuel("Contrôle visuel\n\n4AGADAGS\n") == "4A6ADA65"
    assert jeton_visuel("Contrôle visuel\n\nGEBC2CD4\n") == "6EBC2CD4"


def test_lecture_ciblee_du_jeton_visuel(tmp_path):
    if not tesseract_disponible():
        pytest.skip("Tesseract ou Pillow absent")
    from PIL import Image, ImageDraw, ImageFont
    im = Image.new("RGB", (1000, 300), "white")
    ImageDraw.Draw(im).text((25, 250), "Contrôle visuel : 6EBC2CD4", font=ImageFont.load_default(size=18),
                            fill=(80, 80, 80))
    im.save(tmp_path / "c.png")
    assert ocr.lire_jeton(tmp_path / "c.png") == "6EBC2CD4"


def test_jeton_visuel_enregistre_dans_controles(tmp_path):
    c = base(tmp_path, [("A1", 4500, 0)], captures=("A1",))
    verifier_prix(c, lire=lambda ch, m: "Prix : 4 500 FCFA\nContrôle visuel\n09417D05")
    verifier_prix(c, lire=lambda ch, m: "Prix : 4 500 FCFA\nContrôle visuel\n09417D05")   # pas de doublon
    assert c.execute("SELECT chemin, jeton, jour, source FROM controles").fetchall() == \
        [("/annonce/livre-a1", "09417D05", "2026-11-30", "canvas")]


def test_seconde_execution_sans_doublon_et_suspicion_levee(tmp_path):
    c = base(tmp_path, [("A1", 4500, 1)], captures=("A1",))
    verifier_prix(c, lire=lambda ch, m: "PROMO 3 900 FCFA")
    verifier_prix(c, lire=lambda ch, m: "PROMO 4 500 FCFA")      # le partenaire a corrigé son bandeau
    assert c.execute("SELECT COUNT(*) FROM verifications").fetchone()[0] == 1
    assert c.execute("SELECT statut FROM verifications").fetchone()[0] == "conforme"
    assert c.execute("SELECT COUNT(*) FROM suspicions").fetchone()[0] == 0


def test_une_erreur_de_lecture_n_arrete_pas_le_traitement(tmp_path):
    c = base(tmp_path, [("A1", 4500, 0), ("A2", 2000, 0)], captures=("A1", "A2"))
    def lire(chemin, mode):
        if "A1" in chemin:
            raise ocr.TesseractAbsent("absent")
        return "Prix : 2 000 FCFA"
    messages = []
    assert verifier_prix(c, lire=lire, journaliser=messages.append) == {"illisible": 1, "conforme": 1}
    assert "A1" in messages[0]


# ---- photos presque identiques -----------------------------------------------
def test_distance_de_hamming():
    assert distance("ff00", "ff01") == 1
    assert distance("ff00", "ff") is None


def test_photos_similaires_entre_annonces_differentes_seulement():
    e = [("A1", "a1-800", "f0f0f0f0f0f0f0f0"), ("A1", "a1-400", "f0f0f0f0f0f0f0f1"),   # même annonce : ignoré
         ("A2", "a2-800", "f0f0f0f0f0f0f0f3"),                                         # 2 bits de A1 : suspect
         ("A3", "a3-800", "0f0f0f0f0f0f0f0f")]                                         # très différent
    paires = photos_similaires(e)
    assert {(a, b) for a, _, b, _, _ in paires} == {("A1", "A2")}


def test_signalement_photo_en_base():
    c = sqlite3.connect(":memory:")
    c.execute("CREATE TABLE images_telechargees(annonce TEXT, url TEXT, hash_perceptuel TEXT)")
    c.executemany("INSERT INTO images_telechargees VALUES(?,?,?)",
                  [("A1", "u1", "f0f0f0f0f0f0f0f0"), ("A2", "u2", "f0f0f0f0f0f0f0f1")])
    assert signaler_photos(c) == {"photos comparees": 2, "paires similaires": 1}
    assert sorted(c.execute("SELECT annonce FROM suspicions WHERE type='photo'").fetchall()) == [("A1",), ("A2",)]


# ---- échantillon de référence ------------------------------------------------
def test_modele_reference_vide_et_bandeaux_d_abord(tmp_path):
    c = base(tmp_path, [("A1", 100, 0), ("A2", 200, 1), ("A3", 300, 0)], captures=("A1", "A2", "A3"))
    f = tmp_path / "ref.csv"
    assert modele_reference(c, f, n=2) == 2
    lignes = list(csv.DictReader(open(f, encoding="utf-8")))
    assert [l["annonce"] for l in lignes] == ["A2", "A1"]
    assert all(l["prix_affiche"] == "" for l in lignes)          # jamais rempli automatiquement


def test_taux_de_lecture(tmp_path):
    c = sqlite3.connect(":memory:")
    preparer(c)
    for a, lu in (("A1", 3900), ("A2", 2000), ("A3", None)):
        c.execute("INSERT INTO verifications(annonce, prix_lu, statut, date) VALUES(?,?,?,?)", (a, lu, "x", "d"))
    f = tmp_path / "reference.csv"
    f.write_text("annonce,prix_affiche,releve_par,date,capture,remarque\nA1,3 900,Elie,,,\nA2,2500,Elie,,,\n"
                 "A3,1000,Elie,,,\nA9,700,Elie,,,\nA5,,,,,\n", encoding="utf-8")
    ref = lire_reference(f)
    assert ref == {"A1": 3900, "A2": 2500, "A3": 1000, "A9": 700}          # A5 non rempli : ignoré
    t = taux_lecture(c, ref)
    assert (t["evalues"], t["justes"], t["taux"], t["absents"]) == (3, 1, 0.333, ["A9"])


# ---- OCR réel sur une capture fabriquée --------------------------------------
def tesseract_disponible():
    try:
        ocr.trouver_tesseract()
        import PIL  # noqa: F401
        return True
    except Exception:
        return False


def fausse_capture(chemin, bandeau=None, incruste=None, couleur_incruste=(20, 20, 20), fond=(150, 170, 160)):
    """Capture semblable au bloc d'une fiche : photo (avec bandeau ou promotion incrustée) + infos à droite."""
    from PIL import Image, ImageDraw, ImageFont
    police = lambda t: ImageFont.load_default(size=t)
    im = Image.new("RGB", (1100, 560), "white")
    d = ImageDraw.Draw(im)
    d.rectangle((20, 20, 580, 440), fill=fond)                              # la photo du livre
    if bandeau:                                                             # canvas.bandeau
        d.rectangle((40, 40, 420, 160), fill=(200, 30, 40))
        d.text((60, 70), bandeau, font=police(34), fill="white")
    if incruste:                                                            # texte dans la photo elle-même
        d.text((60, 360), incruste, font=police(30), fill=couleur_incruste)
    d.text((620, 40), "La pirogue de l'harmattan", font=police(30), fill="black")
    d.text((620, 110), "Prix : 4 500 FCFA", font=police(24), fill="black")
    d.text((620, 160), "ISBN 9782788392720   Publiée le 2026-11-08", font=police(18), fill="black")
    im.save(chemin)
    return chemin


ocr_requis = pytest.mark.skipif(not tesseract_disponible(), reason="Tesseract ou Pillow absent")


@ocr_requis
@pytest.mark.parametrize("mode", ["brut", "agrandi", "binarise", "agrandi_binarise", "combine"])
def test_ocr_lit_le_bandeau_d_une_capture(tmp_path, mode):
    chemin = fausse_capture(tmp_path / "A0156.png", bandeau="PROMO 3 900 FCFA")
    assert prix_affiche(ocr.lire_texte(chemin, mode)) == (3900, "bandeau")


@ocr_requis
@pytest.mark.parametrize("couleur, fond", [((20, 20, 20), (150, 170, 160)), ((255, 255, 255), (60, 60, 70))])
def test_ocr_lit_une_promotion_incrustee_dans_la_photo(tmp_path, couleur, fond):
    """Régression : Tesseract ignorait le texte posé sur la photo, l'annonce passait pour conforme."""
    chemin = fausse_capture(tmp_path / "A0210.png", incruste="Soldé : 3 500 FCFA", couleur_incruste=couleur,
                            fond=fond)
    assert prix_affiche(ocr.lire_texte(chemin, "combine")) == (3500, "bandeau")


def test_seuil_otsu_separe_deux_niveaux():
    h = [0] * 256
    h[30], h[220] = 500, 500
    assert 30 <= ocr.seuil_otsu(h) < 220
