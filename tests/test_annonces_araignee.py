"""Mission 2 : l'araignée sur des pages enregistrées, de bout en bout (araignée -> validation -> SQLite), sans réseau."""
import asyncio

import pytest
import scrapy
from scrapy.http import HtmlResponse
from scrapy.spidermiddlewares.httperror import HttpError
from twisted.python.failure import Failure

from vigie.annonces.araignees.wouri import WouriSpider
from vigie.annonces.base import Base
from vigie.annonces.pipelines import SqlitePipeline, ValidationPipeline
from vigie.commun import Config
from scrapy.exceptions import DropItem

BASE = "http://127.0.0.1:8000"
CFG = Config(groupe="G12", courriel="a@b.cm", base_wouri=BASE, delai_wouri=1.2, base_donnees=":memory:")


@pytest.fixture
def spider():
    return WouriSpider(cfg=CFG, jour=lambda: "2026-11-30")


def rep(page, nom, url, **kw):
    req = kw.pop("request", scrapy.Request(url))
    return HtmlResponse(url, body=page(nom).encode(), encoding="utf-8", request=req)


def demarrage(spider):
    async def go():
        return [r async for r in spider.start()]
    return asyncio.run(go())


def test_depart_liste_et_partenaires(spider):
    urls = [r.url for r in demarrage(spider)]
    assert urls == [BASE + "/annonces/", BASE + "/partenaires/"]


def test_liste_donne_jeton_fiches_et_page_suivante(spider, page):
    sorties = list(spider.parse_liste(rep(page, "liste_page1.html", BASE + "/annonces/")))
    jetons = [s for s in sorties if isinstance(s, dict)]
    requetes = [s for s in sorties if isinstance(s, scrapy.Request)]
    assert jetons == [{"genre": "controle", "chemin": "/annonces/", "jeton": "8133aec2ff789bac", "jour": "2026-11-30",
                       "source": "meta-html"}]
    assert len(requetes) == 13                                              # 12 fiches + page suivante
    assert requetes[-1].url == BASE + "/annonces/?page=2" and requetes[-1].callback == spider.parse_liste
    assert requetes[0].cb_kwargs["carte"]["id"] == "A0001"


def test_derniere_page_ne_suit_rien_de_plus(spider, page):
    sorties = list(spider.parse_liste(rep(page, "liste_page14.html", BASE + "/annonces/?page=14")))
    assert not any(isinstance(s, scrapy.Request) and s.callback == spider.parse_liste for s in sorties)


def test_fiche_donne_annonce_jeton_et_partenaire(spider, page):
    url = BASE + "/annonce/les-ombres-de-l-harmattan-a0001"
    carte = {"id": "A0001", "prix": 24000, "miniature": BASE + "/images/a/p6fef8b4da4-400.jpg"}
    sorties = list(spider.parse_fiche(rep(page, "fiche_simple_a0001.html", url), carte=carte))
    genres = [s["genre"] for s in sorties if isinstance(s, dict)]
    assert genres == ["controle", "annonce"]
    annonce = next(s for s in sorties if isinstance(s, dict) and s["genre"] == "annonce")
    assert annonce["incoherences"] == "" and len(annonce["photos"]) == 3        # la miniature de la liste = le 400 px
    suite = [s for s in sorties if isinstance(s, scrapy.Request)]
    assert [r.url for r in suite] == [BASE + "/partenaire/bouquinerie-nde"]


def test_ecart_de_prix_entre_liste_et_fiche_note_pas_corrige(spider, page):
    url = BASE + "/annonce/x-a0001"
    carte = {"id": "A0001", "prix": 19000, "miniature": None}
    annonce = next(s for s in spider.parse_fiche(rep(page, "fiche_simple_a0001.html", url), carte=carte)
                   if isinstance(s, dict) and s["genre"] == "annonce")
    assert annonce["prix"] == 24000 and "prix liste 19000 / fiche 24000" in annonce["incoherences"]


def test_page_d_un_autre_groupe_signalee_une_fois(spider, page, caplog):
    autre = page("liste_page1.html").replace('data-groupe="G12"', 'data-groupe="G07"')
    r = HtmlResponse(BASE + "/annonces/", body=autre.encode(), encoding="utf-8")
    with caplog.at_level("ERROR"):
        list(spider.parse_liste(r))
        list(spider.parse_liste(r))
    assert sum("G07" in m for m in caplog.messages) == 1


def test_erreur_http_devient_un_rejet(spider):
    req = scrapy.Request(BASE + "/annonce/disparue-a0999")
    resp = HtmlResponse(req.url, status=404, request=req)
    echec = Failure(HttpError(resp))
    echec.request = req
    assert list(spider.erreur(echec)) == [{"genre": "rejet", "url": req.url, "motif": "HTTP 404"}]


def test_collecte_complete_sur_pages_enregistrees_puis_seconde_execution(spider, page):
    """Les pages enregistrées passent par l'araignée et les pipelines ; relancer ne crée aucun doublon."""
    pages = {
        BASE + "/annonces/": ("liste_page1.html", spider.parse_liste),
        BASE + "/annonce/les-ombres-de-l-harmattan-a0001": ("fiche_simple_a0001.html", spider.parse_fiche),
        BASE + "/annonce/la-maison-d-ebolowa-a0133": ("fiche_galerie_a0133.html", spider.parse_fiche),
        BASE + "/annonce/la-pirogue-de-l-harmattan-a0156": ("fiche_bandeau_a0156.html", spider.parse_fiche),
        BASE + "/partenaires/": ("partenaires.html", spider.parse_partenaires),
        BASE + "/partenaire/bouquinerie-nde": ("partenaire_bouquinerie-nde.html", spider.parse_partenaire),
    }
    base = Base()
    valide = ValidationPipeline(base, jour=lambda: "2026-11-30")
    ecrit = SqlitePipeline(base, horodatage=lambda: "2026-11-30T10:00:00+00:00")

    def collecte():
        # départ réel + deux fiches que les pages de liste suivantes (non enregistrées) auraient fait découvrir
        file, vus = [scrapy.Request(BASE + "/annonces/"), scrapy.Request(BASE + "/partenaires/"),
                     scrapy.Request(BASE + "/annonce/la-maison-d-ebolowa-a0133"),
                     scrapy.Request(BASE + "/annonce/la-pirogue-de-l-harmattan-a0156")], set()
        while file:
            r = file.pop(0)
            if r.url in vus or r.url not in pages:
                continue                                                    # dupefilter ; page non enregistrée
            vus.add(r.url)
            nom, cb = pages[r.url]
            for s in cb(rep(page, nom, r.url), **r.cb_kwargs):
                if isinstance(s, scrapy.Request):
                    file.append(s)
                else:
                    try:
                        ecrit.process_item(valide.process_item(s))
                    except DropItem:
                        pass

    collecte()
    tables = ("annonces", "photos", "controles", "partenaires", "photos_partenaires", "rejets")
    premiere = {t: base.compter(t) for t in tables}
    assert premiere["annonces"] == 3 and premiere["photos"] == 9 and premiere["partenaires"] == 1
    assert premiere["photos_partenaires"] == 6 and premiere["rejets"] == 0
    assert premiere["controles"] == 6                  # liste, 3 fiches, /partenaires/, 1 partenaire
    collecte()
    assert {t: base.compter(t) for t in tables} == premiere                  # aucun doublon
    assert base.c.execute("SELECT bandeau, nb_photos_galerie FROM annonces WHERE id='A0156'").fetchone() == (1, 2)
