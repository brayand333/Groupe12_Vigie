"""Mission 2 : le middleware Scrapy applique la politique de la Mission 1 (robots.txt, rythme, Retry-After, journal)."""
import asyncio

import pytest
from scrapy import Request
from scrapy.exceptions import IgnoreRequest
from scrapy.http import HtmlResponse

from vigie.annonces.middleware import PolitesseMiddleware
from vigie.commun import Journal, Politesse, RegleSource

ROBOTS = "User-agent: *\nDisallow: /recherche\nDisallow: /images/originaux/\nCrawl-delay: 1\n"
H = "http://site"


class Temps:
    def __init__(self):
        self.t, self.pauses = 1000.0, []

    def horloge(self):
        return self.t

    async def dormir(self, s):
        self.pauses.append(s)
        self.t += s


@pytest.fixture
def mw():
    tps = Temps()
    regle = RegleSource("wouri", H, "VigieWouri/1.0 (+G12; a@b.cm)", delai_min=1.2, max_simultanees=2)
    pol = Politesse(regle, tps.horloge)
    pol.charger_robots(200, ROBOTS)
    journal = Journal()
    return PolitesseMiddleware(pol, journal, dormir=tps.dormir), tps, journal


def run(coro):
    return asyncio.run(coro)


def reponse(req, statut=200, corps="ok", **entetes):
    return HtmlResponse(req.url, status=statut, body=corps.encode(), headers=entetes, request=req)


def test_adresse_interdite_jamais_envoyee(mw):
    m, tps, journal = mw
    for chemin in ("/recherche?q=ab", "/images/originaux/x.jpg"):
        with pytest.raises(IgnoreRequest):
            run(m.process_request(Request(H + chemin)))
    assert tps.pauses == [] and journal.compter() == 0          # aucune attente, aucune requête
    assert len(m.politesse.refuses) == 2


def test_rythme_entre_deux_requetes(mw):
    m, tps, _ = mw
    run(m.process_request(Request(H + "/annonces/")))
    run(m.process_request(Request(H + "/annonces/?page=2")))
    assert tps.pauses == [pytest.approx(1.2)]                    # la 2e attend le délai ; la 1re part tout de suite


def test_429_avec_retry_after_retarde_la_suivante(mw):
    m, tps, journal = mw
    req = Request(H + "/annonce/x-a0001")
    run(m.process_request(req))
    suite = m.process_response(req, reponse(req, 429, **{"Retry-After": "7"}))
    assert isinstance(suite, Request) and suite.meta["vigie_essai"] == 1      # la requête est rejouée
    run(m.process_request(Request(H + "/autre")))                              # même une autre page doit attendre
    assert tps.pauses[-1] >= 7 - 1e-9
    assert journal.lignes()[0][2] == 429


def test_429_sans_retry_after_au_moins_5_secondes_puis_doublees(mw):
    m, tps, _ = mw
    req = Request(H + "/annonce/x-a0001")
    run(m.process_request(req))
    r2 = m.process_response(req, reponse(req, 429))
    run(m.process_request(r2))
    assert tps.pauses[-1] >= 5 - 1e-9
    r3 = m.process_response(r2, reponse(r2, 503))
    run(m.process_request(r3))
    assert tps.pauses[-1] >= 10 - 1e-9


def test_essais_epuises_rend_la_reponse_sans_boucler(mw):
    m, _, _ = mw
    req = Request(H + "/x", meta={"vigie_essai": m.essais - 1})
    rep = reponse(req, 429, **{"Retry-After": "1"})
    assert m.process_response(req, rep) is rep


def test_reponse_normale_journalisee(mw):
    m, _, journal = mw
    req = Request(H + "/annonces/", meta={"download_latency": 0.042})
    rep = reponse(req, 200, "x" * 120)
    assert m.process_response(req, rep) is rep
    assert journal.lignes()[0][:5] == ("wouri", H + "/annonces/", 200, 120, 42)


def test_erreur_reseau_journalisee_et_rejouee(mw):
    m, _, journal = mw
    req = Request(H + "/x")
    suite = m.process_exception(req, ConnectionRefusedError("refusé"))
    assert isinstance(suite, Request) and journal.lignes()[0][2] == 0


def test_ignore_request_n_est_pas_rejoue(mw):
    m, _, journal = mw
    assert m.process_exception(Request(H + "/recherche"), IgnoreRequest()) is None and journal.compter() == 0


def test_429_vaut_aussi_pour_une_requete_deja_en_attente(mw):
    """B a réservé son créneau avant que A reçoive son 429 : B doit tout de même respecter le Retry-After de A."""
    m, tps, _ = mw
    a = Request(H + "/annonce/a")
    run(m.process_request(a))                                   # A part
    declenche = []
    dormir_normal = m._dormir

    async def dormir_avec_429(s):
        if not declenche:                                       # pendant la 1re attente de B, la réponse de A arrive
            declenche.append(1)
            m.process_response(a, reponse(a, 429, **{"Retry-After": "7"}))
        await dormir_normal(s)

    m._dormir = dormir_avec_429
    t0 = tps.t
    run(m.process_request(Request(H + "/annonce/b")))
    assert tps.t - t0 >= 7 - 1e-9                               # B n'est pas parti 1,2 s après A
