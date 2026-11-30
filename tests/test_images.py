"""Mission 4 : tests du téléchargeur d'images (code de vigie/images/), sans le site (MockTransport)."""
import asyncio
import io
import sqlite3

import httpx2
import pytest

PIL = pytest.importorskip("PIL")
pytest.importorskip("imagehash")
from PIL import Image  # noqa: E402

from vigie.annonces.base import Base  # noqa: E402
from vigie.commun import ClientAsync, Journal, RegleSource  # noqa: E402
from vigie.images.collecte import licence_autorisee, telecharger_photos  # noqa: E402
from vigie.images.telechargement import TelechargeurImages, lire_exif  # noqa: E402

ROBOTS = "User-agent: *\nDisallow: /images/originaux/\nCrawl-delay: 1\n"
HTML = b"<!doctype html><html><body>Erreur</body></html>"


def jpeg(description="controle=9ae0b454eda8cf40", gps=False):
    """JPEG semblable à ceux du site : jeton dans ImageDescription, appareil, date, GPS facultatif."""
    exif = Image.Exif()
    exif[270], exif[271], exif[272], exif[306] = description, "Apple", "iPhone 12", "2026:09:19 21:52:00"
    if gps:
        g = exif.get_ifd(0x8825)
        g[1], g[2], g[3], g[4] = "N", (4.0, 3.0, 0.0), "E", (9.0, 42.0, 0.0)
    b = io.BytesIO()
    Image.new("RGB", (80, 60), (120, 40, 90)).save(b, "JPEG", exif=exif)
    return b.getvalue()


class Temps:
    def __init__(self): self.t = 1000.0
    def horloge(self): return self.t
    async def dormir(self, s): self.t += s


def site(fichiers):
    recues = []

    def h(req):
        recues.append(req)
        if req.url.path == "/robots.txt":
            return httpx2.Response(200, text=ROBOTS)
        rep = fichiers.get(req.url.path)
        if callable(rep):
            rep = rep(req)
        if rep is None:
            return httpx2.Response(404)
        statut, entetes, corps = rep
        return httpx2.Response(statut, headers=entetes, content=corps)
    return httpx2.MockTransport(h), recues


def regle():
    return RegleSource("wouri", "http://site", "VigieWouri/1.0 (+G12; test)", delai_min=1.2, max_simultanees=2)


def telecharger(tmp_path, fichiers, url, etag=None):
    tr, recues = site(fichiers)
    tps = Temps()

    async def go():
        client = ClientAsync(regle(), Journal(), transport=tr, dormir=tps.dormir, horloge=tps.horloge)
        async with TelechargeurImages(regle(), Journal(), dossier=tmp_path, client=client) as t:
            return await t.telecharger(url, etag=etag)
    return asyncio.run(go()), recues


def test_un_fichier_qui_n_est_pas_une_image_est_refuse(tmp_path):
    r, _ = telecharger(tmp_path, {"/a.jpg": (200, {"Content-Type": "image/jpeg"}, HTML)}, "/a.jpg")
    assert r.statut == "rejete"
    assert not [p for p in tmp_path.iterdir() if p.suffix == ".image"]


def test_type_annonce_non_image_refuse_avant_ecriture(tmp_path):
    r, _ = telecharger(tmp_path, {"/a.jpg": (200, {"Content-Type": "text/html"}, HTML)}, "/a.jpg")
    assert r.statut == "rejete" and "text/html" in r.erreur


def test_image_telechargee_avec_sha256_phash_exif_et_jeton(tmp_path):
    contenu = jpeg(gps=True)
    r, _ = telecharger(tmp_path, {"/a.jpg": (200, {"Content-Type": "image/jpeg", "ETag": '"v1"'}, contenu)},
                       "/a.jpg")
    assert r.statut == "telecharge" and r.etag == '"v1"' and r.taille == len(contenu)
    assert r.hash_perceptuel and len(r.sha256) == 64
    assert r.jeton == "9ae0b454eda8cf40" and r.appareil == "iPhone 12"
    assert round(r.latitude, 2) == 4.05 and round(r.longitude, 2) == 9.7


def test_if_none_match_envoye_et_304(tmp_path):
    r, recues = telecharger(tmp_path, {"/a.jpg": (304, {"ETag": '"v1"'}, b"")}, "/a.jpg", etag='"v1"')
    assert r.statut == "non_modifie"
    assert recues[-1].headers["If-None-Match"] == '"v1"'


def test_trop_gros_annonce_refuse(tmp_path):
    r, _ = telecharger(tmp_path, {"/a.jpg": (200, {"Content-Type": "image/jpeg",
                                                   "Content-Length": str(50 * 1024 * 1024)}, b"x")}, "/a.jpg")
    assert r.statut == "rejete"


def test_lire_exif_sans_jeton():
    chemin = io.BytesIO(jpeg(description="photo de vacances"))
    assert lire_exif(chemin)["jeton"] is None


def test_etag_lu_dans_images_telechargees_et_jeton_dans_controles(tmp_path):
    base = Base()
    base.c.executemany("INSERT INTO photos(annonce, url, largeur, origine) VALUES (?,?,?,?)",
                       [("A1", "http://site/images/a/p1-800.jpg", 800, "fiche")])
    base.c.execute("INSERT INTO images_telechargees(annonce, url, etag) VALUES ('A1', "
                   "'http://site/images/a/p1-800.jpg', '\"ancien\"')")
    base.c.commit()
    vus = []

    def reponse(req):
        vus.append(req.headers.get("If-None-Match"))
        return 200, {"Content-Type": "image/jpeg", "ETag": '"neuf"'}, jpeg()
    tr, _ = site({"/images/a/p1-800.jpg": reponse})
    tps = Temps()
    import vigie.images.collecte as col
    origine = col.TelechargeurImages

    class Avec(origine):                      # même téléchargeur, client simulé
        def __init__(self, regle, journal, dossier):
            super().__init__(regle, journal, dossier, client=ClientAsync(regle, journal, transport=tr,
                                                                         dormir=tps.dormir, horloge=tps.horloge))
    col.TelechargeurImages = Avec
    try:
        stats = asyncio.run(telecharger_photos(base, regle(), Journal(), dossier=tmp_path))
    finally:
        col.TelechargeurImages = origine
    assert vus == ['"ancien"']                # l'ETag connu est bien envoyé (la requête ne plante plus)
    assert stats["telechargees"] == 1 and stats["jetons_image"] == 1
    assert base.c.execute("SELECT jeton, source FROM controles").fetchall() == [("9ae0b454eda8cf40", "image")]


@pytest.mark.parametrize("licence, ok", [("CC BY-SA 4.0", True), ("CC0", True), ("Public domain", True),
                                         ("CC BY 2.0", True), ("CC BY-NC-SA 2.0", False), ("CC BY-ND 4.0", False)])
def test_licences_commons(licence, ok):
    assert licence_autorisee({"LicenseShortName": {"value": licence}}) is ok
