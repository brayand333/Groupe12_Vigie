"""Mission 3 : tests sans navigateur ni site (fausse page, fausses routes, transport simulé)."""
import hashlib
from datetime import date
import httpx2
import pytest
from vigie.annonces.modeles import Annonce, Photo
from vigie.captures import galerie, espace
from vigie.captures.base import BaseCaptures, ecrire_capture, sha256
from vigie.captures.navigateur import FENETRE, ECHELLE, options_contexte
from vigie.captures.reseau import RouteurPolitesse
from vigie.commun import ClientSync, Journal, RegleSource, Interdit, charger
from vigie.commun.politesse import Politesse

HOTE = "127.0.0.1:8000"
SITE = f"http://{HOTE}"
ROBOTS = "User-agent: *\nDisallow: /recherche\nDisallow: /images/originaux/\nCrawl-delay: 1\n"


# ---- galerie au défilement ----------------------------------------------------
class FausseGalerie:
    """Une image de plus se charge à chaque défilement, jusqu'à `max_images`."""
    def __init__(self, max_images, en_bas_apres=2):
        self.n, self.max, self.defilements, self.en_bas_apres = 0, max_images, 0, en_bas_apres

    def evaluate(self, js, arg=None):
        if js == galerie.JS_IMAGES:
            return [{"src": f"/images/a/p{i}-800.jpg", "srcset": f"/images/a/p{i}-400.jpg 400w, /images/a/p{i}-800.jpg 800w",
                     "chargee": True, "galerie": True} for i in range(self.n)]
        if js == galerie.JS_DEFILER:
            self.defilements += 1
            self.n = min(self.max, self.n + 1)
            return [self.defilements * 100, 1000, 900]
        return None

    def wait_for_timeout(self, ms): pass


def test_defilement_jusqu_a_toutes_les_photos():
    p = FausseGalerie(max_images=3)
    etat = galerie.defiler_galerie(p, nb_attendu=3)
    assert etat["complet"] and etat["chargees"] == 3 and p.defilements == 3


def test_aucun_defilement_si_pas_de_galerie():
    p = FausseGalerie(max_images=0)
    etat = galerie.defiler_galerie(p, nb_attendu=0)
    assert etat["complet"] and p.defilements == 0


def test_galerie_incomplete_signalee_sans_boucle_infinie():
    class Bloquee(FausseGalerie):
        def evaluate(self, js, arg=None):
            if js == galerie.JS_DEFILER:
                return [950, 1000, 900]        # déjà en bas, rien ne se charge
            return super().evaluate(js, arg)
    etat = galerie.defiler_galerie(Bloquee(max_images=0), nb_attendu=2, max_tours=40)
    assert not etat["complet"] and etat["tours"] < 10


def test_photos_toutes_tailles_sans_doublon():
    entrees = FausseGalerie(2); entrees.n = 2
    photos = galerie.photos_de_page(entrees.evaluate(galerie.JS_IMAGES), SITE + "/annonce/x")
    assert sorted(p["largeur"] for p in photos if p["url"].endswith(("p0-400.jpg", "p0-800.jpg"))) == [400, 800]
    assert len({p["url"] for p in photos}) == len(photos) == 4


# ---- captures comparables -------------------------------------------------------
def test_fenetre_et_echelle_fixes():
    o = options_contexte("VigieWouri/1.0 (+G12; a@b.cm)")
    assert o["viewport"] == FENETRE == {"width": 1280, "height": 900} and o["device_scale_factor"] == ECHELLE == 1
    assert o["locale"] == "fr-FR" and o["timezone_id"] == "Africa/Douala" and o["reduced_motion"] == "reduce"


def annonce_modele(ref="A0003"):
    return Annonce(id=ref, url=f"{SITE}/annonce/x-{ref.lower()}", titre="T", isbn="9782368025208", prix=1000, etat="usé",
                   partenaire_slug="p", partenaire="P", ville="Douala", publiee_le=date(2026, 9, 1),
                   photos=[Photo(url=f"{SITE}/images/a/p1-400.jpg", largeur=400, origine="fiche")])


def test_capture_ecrite_avec_sha256_et_sans_doublon(tmp_path):
    base = BaseCaptures()
    png = b"\x89PNG-contenu-de-test"
    for _ in range(2):
        ecrire_capture(base, tmp_path, "A0003", f"{SITE}/annonce/x", png, "2026-11-30", "chromium 159")
    lignes = base.c.execute("SELECT annonce, chemin, sha256, date, url, navigateur FROM captures").fetchall()
    assert len(lignes) == 1
    assert lignes[0][1] == "captures/2026-11-30/A0003.png" and lignes[0][2] == hashlib.sha256(png).hexdigest()
    assert (tmp_path / "captures/2026-11-30/A0003.png").read_bytes() == png and lignes[0][5] == "chromium 159"


def test_photos_de_galerie_survivent_a_une_nouvelle_collecte_des_annonces():
    base = BaseCaptures()
    base.enregistrer_annonce(annonce_modele())
    base.enregistrer_photos_galerie("A0003", [{"url": f"{SITE}/images/a/g1-800.jpg", "largeur": 800},
                                              {"url": f"{SITE}/images/a/p1-400.jpg", "largeur": 400}])   # la 2e est déjà connue
    assert base.nb_photos_galerie_en_base("A0003") == 1
    base.enregistrer_annonce(annonce_modele())                    # la mission 2 repasse le même jour
    base.enregistrer_photos_galerie("A0003", [{"url": f"{SITE}/images/a/g1-800.jpg", "largeur": 800}])
    assert base.nb_photos_galerie_en_base("A0003") == 1 and base.compter("photos") == 2


def test_annonces_a_capturer_filtre_et_limite():
    base = BaseCaptures()
    for r in ("A0001", "A0002", "A0003"):
        base.enregistrer_annonce(annonce_modele(r))
    assert [a["id"] for a in base.annonces_a_capturer(ids=["A0002"])] == ["A0002"]
    assert len(base.annonces_a_capturer(maximum=2)) == 2


# ---- routeur de politesse pour le navigateur -----------------------------------
class FausseReponse:
    def __init__(self, status=200, corps=b"x", entetes=None):
        self.status, self._c, self.headers = status, corps, entetes or {}
    def body(self): return self._c


class FausseRequete:
    def __init__(self, url, type_="document"): self.url, self.resource_type = url, type_


class FausseRoute:
    def __init__(self, url, type_="document", reponses=None):
        self.request, self.reponses, self.actions, self.fetchs = FausseRequete(url, type_), list(reponses or [FausseReponse()]), [], 0
    def fetch(self, **kw):
        assert kw.get("max_redirects") == 0                  # les redirections sont laissées au navigateur
        self.fetchs += 1
        return self.reponses.pop(0) if len(self.reponses) > 1 else self.reponses[0]
    def abort(self): self.actions.append("abort")
    def fulfill(self, **kw): self.actions.append("fulfill")
    def continue_(self): self.actions.append("continue")


class Temps:
    def __init__(self): self.t = 1000.0; self.pauses = []
    def horloge(self): return self.t
    def dormir(self, s): self.pauses.append(s); self.t += s


def routeur():
    tps = Temps()
    pol = Politesse(RegleSource("wouri", SITE, "VigieWouri/1.0 (+G12; a@b.cm)", delai_min=1.2), horloge=tps.horloge)
    pol.charger_robots(200, ROBOTS)
    return RouteurPolitesse(pol, Journal(), "wouri", HOTE, dormir=tps.dormir), pol, tps


def test_navigateur_n_envoie_jamais_une_adresse_interdite():
    r, pol, _ = routeur()
    for u in (f"{SITE}/recherche?q=ab", f"{SITE}/images/originaux/a.jpg"):
        route = FausseRoute(u)
        r(route)
        assert route.actions == ["abort"] and route.fetchs == 0
    assert len(pol.refuses) == 2


def test_navigateur_ne_parle_qu_au_site_wouri():
    r, _, _ = routeur()
    route = FausseRoute("https://cdn.exemple.org/lib.js", "script")
    r(route)
    assert route.actions == ["abort"] and route.fetchs == 0 and r.etrangeres == ["https://cdn.exemple.org/lib.js"]


def test_navigateur_requetes_espacees_et_journalisees():
    r, _, tps = routeur()
    for i in range(3):
        r(FausseRoute(f"{SITE}/annonce/a{i}"))
    assert all(p >= 1.2 - 1e-9 for p in tps.pauses[1:]) and r.journal.compter(statut=200) == 3


def test_navigateur_429_rejoue_apres_retry_after():
    r, pol, tps = routeur()
    route = FausseRoute(f"{SITE}/annonce/a1", reponses=[FausseReponse(429, entetes={"retry-after": "9"}), FausseReponse(200)])
    r(route)
    assert route.fetchs == 2 and route.actions == ["fulfill"] and max(tps.pauses) >= 9.0
    assert r.journal.compter(statut=429) == 1


def test_navigateur_ressources_statiques_demandees_une_seule_fois():
    r, _, _ = routeur()
    a, b = FausseRoute(f"{SITE}/static/style.css", "stylesheet"), FausseRoute(f"{SITE}/static/style.css", "stylesheet")
    r(a); r(b)
    assert a.fetchs == 1 and b.fetchs == 0 and b.actions == ["fulfill"]
    i1, i2 = FausseRoute(f"{SITE}/images/a/p.jpg", "image"), FausseRoute(f"{SITE}/images/a/p.jpg", "image")
    r(i1); r(i2)
    assert i1.fetchs == 1 and i2.fetchs == 1                       # les images ne sont jamais mises en cache


# ---- espace partenaire : repérage puis rejeu HTTP ----------------------------------
def test_aplatir_stats_trouve_la_liste_par_annonce():
    charge = {"groupe": "G12", "annonces": [{"id": "A0001", "vues": 10, "favoris": 2}, {"id": "A0002", "vues": 4, "favoris": 0}]}
    assert espace.aplatir_stats(charge) == [("A0001", {"vues": 10, "favoris": 2}), ("A0002", {"vues": 4, "favoris": 0})]
    assert espace.aplatir_stats({"total": 3}) == []


def test_cookie_et_entetes_rejoues():
    assert espace.en_tete_cookie([{"name": "sid", "value": "abc"}, {"name": "x", "value": "1"}]) == "sid=abc; x=1"
    e = espace.entetes_a_rejouer({"Cookie": "sid=abc", "Host": "h", "User-Agent": "u", "X-Jeton": "t", "Accept": "application/json",
                                  "sec-fetch-mode": "cors"})
    assert e == {"X-Jeton": "t", "Accept": "application/json"}


def test_choisir_appel_json_ignore_le_non_json_et_les_erreurs():
    appels = [{"methode": "GET", "url": "/a", "statut": 200, "corps": "<html>"},
              {"methode": "GET", "url": "/b", "statut": 500, "corps": "{}"},
              {"methode": "POST", "url": "/c", "statut": 200, "corps": "{}"},
              {"methode": "GET", "url": "/d", "statut": 200, "corps": '{"ok": 1}'}]
    assert espace.choisir_appel_json(appels)["url"] == "/d"


def test_rejeu_http_avec_cookie_et_politesse():
    vus = []
    def h(req):
        vus.append((req.url.path, req.headers.get("cookie"), req.headers.get("x-jeton")))
        return httpx2.Response(200, json={"annonces": [{"id": "A0001", "vues": 7}]}) if req.url.path == "/espace/api/stats" \
            else httpx2.Response(200, text=ROBOTS)
    tps = Temps()
    client = ClientSync(RegleSource("wouri", SITE, "VigieWouri/1.0 (+G12; a@b.cm)", delai_min=1.2), Journal(),
                        transport=httpx2.MockTransport(h), dormir=tps.dormir, horloge=tps.horloge)
    appel = {"url": f"{SITE}/espace/api/stats", "entetes": {"X-Jeton": "t1", "Cookie": "ancien"}}
    statut, texte = espace.rejouer(client, appel, [{"name": "sid", "value": "abc"}])
    assert statut == 200 and '"vues":7' in texte.replace(" ", "")
    assert ("/espace/api/stats", "sid=abc", "t1") in vus
    with pytest.raises(Interdit):
        client.get("/recherche?q=a")


def test_stats_enregistrees_sans_doublon():
    base = BaseCaptures()
    for _ in range(2):
        base.enregistrer_api("2026-11-30", f"{SITE}/espace/api/stats", 200, '{"a": 1}')
        base.enregistrer_stats("2026-11-30", [("A0001", {"vues": 7})])
    assert base.compter("api_partenaire") == 1 and base.compter("stats_annonces") == 1


def test_navigateur_configurable_dans_env(tmp_path):
    f = tmp_path / ".env"
    f.write_text("VIGIE_GROUPE=G12\nVIGIE_COURRIEL=equipe.g12@gmail.com\nVIGIE_NAVIGATEUR=msedge\n")
    assert charger(str(f)).navigateur == "msedge"
    f.write_text("VIGIE_GROUPE=G12\nVIGIE_COURRIEL=equipe.g12@gmail.com\n")
    assert charger(str(f)).navigateur == "chromium"


def test_differences_lisibles_entre_deux_charges():
    a = {"total": 3, "annonces": [{"id": "A1", "vues": 10}, {"id": "A2", "vues": 4}], "genere_le": "10:00"}
    b = {"total": 3, "annonces": [{"id": "A1", "vues": 11}, {"id": "A2", "vues": 4}], "genere_le": "10:01", "jeton": "x"}
    d = espace.differences(a, b)
    assert "annonces[0].vues: 10 -> 11" in d and "genere_le: '10:00' -> '10:01'" in d and any("jeton" in x for x in d)
    assert espace.differences(a, a) == []
