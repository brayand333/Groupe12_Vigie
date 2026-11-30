"""Araignée Wouri : liste paginée -> fiches des annonces -> pages partenaires. Elle ne produit que des items bruts ;
la validation (Pydantic) et l'enregistrement (SQLite) sont dans les pipelines."""
from datetime import date
from urllib.parse import urljoin

import scrapy
from scrapy import Selector

from vigie.annonces import analyse


def aujourdhui():
    return date.today().isoformat()


class WouriSpider(scrapy.Spider):
    name = "wouri"

    def __init__(self, cfg=None, jour=aujourdhui, **kw):
        super().__init__(**kw)
        self.cfg, self.jour = cfg, jour
        self._groupe_signale = False

    @classmethod
    def from_crawler(cls, crawler, *args, **kwargs):
        spider = super().from_crawler(crawler, *args, **kwargs)
        spider.cfg = spider.cfg or crawler.settings.get("VIGIE_CFG")
        return spider

    # --- départ ------------------------------------------------------------------------------------------------
    async def start(self):
        base = self.cfg.base_wouri
        yield scrapy.Request(urljoin(base + "/", "annonces/"), self.parse_liste, errback=self.erreur)
        yield scrapy.Request(urljoin(base + "/", "partenaires/"), self.parse_partenaires, errback=self.erreur)

    # --- jetons ------------------------------------------------------------------------------------------------
    def _controle(self, jeton, url):
        """Item `controle` pour le jeton du <meta>. Signale (une fois) une page d'un autre groupe."""
        if not jeton:
            return None
        if jeton.get("groupe") and jeton["groupe"] != self.cfg.groupe and not self._groupe_signale:
            self._groupe_signale = True
            self.logger.error("La page annonce le groupe %s mais VIGIE_GROUPE vaut %s : le site et .env ne "
                              "correspondent pas.", jeton["groupe"], self.cfg.groupe)
        return {"genre": "controle", "chemin": analyse.chemin(url), "jeton": jeton["jeton"],
                "jour": self.jour(), "source": "meta-html"}

    # --- callbacks ---------------------------------------------------------------------------------------------
    def parse_liste(self, response):
        liste = analyse.analyser_liste(Selector(text=response.text), response.url)
        c = self._controle(liste["controle"], response.url)
        if c:
            yield c
        for carte in liste["cartes"]:
            if carte["url"]:
                yield scrapy.Request(carte["url"], self.parse_fiche, cb_kwargs={"carte": carte}, errback=self.erreur)
        if liste["suivante"]:
            yield scrapy.Request(liste["suivante"], self.parse_liste, errback=self.erreur)

    def parse_fiche(self, response, carte=None):
        f = analyse.analyser_fiche(Selector(text=response.text), response.url)
        c = self._controle(f["controle"], response.url)
        if c:
            yield c
        yield self.item_annonce(f, carte or {})
        if f["partenaire_url"]:
            yield scrapy.Request(f["partenaire_url"], self.parse_partenaire, errback=self.erreur)

    def parse_partenaires(self, response):
        sel = Selector(text=response.text)
        c = self._controle(analyse.jeton_meta(sel), response.url)
        if c:
            yield c
        for u in analyse.liens_partenaires(sel, response.url):
            yield scrapy.Request(u, self.parse_partenaire, errback=self.erreur)

    def parse_partenaire(self, response):
        p = analyse.analyser_partenaire(Selector(text=response.text), response.url)
        c = self._controle(p.pop("controle"), response.url)
        if c:
            yield c
        yield {"genre": "partenaire", **p}

    def erreur(self, failure):
        """Page inaccessible : elle est journalisée comme rejet, la collecte continue."""
        requete = failure.request
        reponse = getattr(failure.value, "response", None)
        motif = f"HTTP {reponse.status}" if reponse is not None else f"{failure.type.__name__}: {failure.value}"
        self.logger.warning("Échec %s : %s", requete.url, motif)
        yield {"genre": "rejet", "url": requete.url, "motif": motif}

    # --- construction d'une annonce ----------------------------------------------------------------------------
    @staticmethod
    def item_annonce(f, carte):
        """Fusionne la fiche et la carte de la liste. Les écarts entre sources sont notés, pas corrigés."""
        photos = list(f["photos"])
        if carte.get("miniature") and carte["miniature"] not in {p["url"] for p in photos}:
            photos.append({"url": carte["miniature"], "largeur": analyse.largeur_url(carte["miniature"]), "origine": "liste"})
        ecarts = []
        if carte.get("prix") is not None and carte["prix"] != f["prix"]:
            ecarts.append(f"prix liste {carte['prix']} / fiche {f['prix']}")
        if f["prix_visible"] is not None and f["prix_visible"] != f["prix"]:
            ecarts.append(f"prix texte {f['prix_visible']} / JSON-LD {f['prix']}")
        if carte.get("id") and carte["id"] != f["id"]:
            ecarts.append(f"identifiant liste {carte['id']} / fiche {f['id']}")
        if not f["json_ld_present"]:
            ecarts.append("JSON-LD absent")
        return {
            "genre": "annonce", "id": f["id"], "url": f["url"], "titre": f["titre"], "auteur": f["auteur"],
            "isbn": f["isbn"], "prix": f["prix"], "devise": f["devise"], "etat": f["etat"],
            "partenaire_slug": f["partenaire_slug"], "partenaire": f["partenaire"], "ville": f["ville"],
            "publiee_le": f["publiee_le"], "description": f["description"],
            "nb_photos_galerie": f["nb_photos_galerie"], "bandeau": f["bandeau"],
            "incoherences": "; ".join(ecarts), "photos": photos,
        }
