"""Pipelines Scrapy : 1) validation Pydantic (les rejets sont journalisés), 2) enregistrement SQLite."""
import logging
from datetime import date

from pydantic import ValidationError
from scrapy.exceptions import DropItem

from .base import Base, maintenant
from .modeles import Annonce, Controle, Partenaire

MODELES = {"annonce": Annonce, "partenaire": Partenaire, "controle": Controle}
log = logging.getLogger("vigie.annonces")


def aujourdhui():
    return date.today().isoformat()


def motif_pydantic(e: ValidationError):
    return "; ".join(f"{'.'.join(str(x) for x in err['loc'])}: {err['msg']}" for err in e.errors())


class ValidationPipeline:
    """Valide chaque item avec son modèle. Un item invalide n'atteint jamais la base : il est écrit dans `rejets`."""

    def __init__(self, base, jour=aujourdhui, stats=None):
        self.base, self.jour, self.stats = base, jour, stats

    @classmethod
    def from_crawler(cls, crawler):
        cfg = crawler.settings.get("VIGIE_CFG")
        return cls(Base(cfg.base_donnees), stats=crawler.stats)

    def close_spider(self, spider=None):
        self.base.fermer()

    def _compter(self, cle):
        if self.stats:
            self.stats.inc_value(cle)

    def process_item(self, item, spider=None):
        genre = item.get("genre")
        if genre == "rejet":                       # erreur de téléchargement signalée par l'araignée
            self.base.enregistrer_rejet(item["url"], self.jour(), item["motif"])
            self._compter("vigie/rejets")
            raise DropItem(f"{item['url']} : {item['motif']}")
        modele = MODELES.get(genre)
        if modele is None:
            raise DropItem(f"genre d'item inconnu : {genre!r}")
        donnees = {k: v for k, v in item.items() if k != "genre"}
        try:
            return {"genre": genre, "objet": modele.model_validate(donnees)}
        except ValidationError as e:
            motif = motif_pydantic(e)
            log.warning("Rejet %s %s : %s", genre, item.get("url") or item.get("chemin"), motif)
            self.base.enregistrer_rejet(item.get("url") or item.get("chemin") or "?", self.jour(), motif,
                                        {k: item.get(k) for k in ("id", "titre", "nom", "prix", "isbn", "etat") if k in item})
            self._compter("vigie/rejets")
            raise DropItem(motif)


class SqlitePipeline:
    def __init__(self, base, horodatage=maintenant, stats=None):
        self.base, self.horodatage, self.stats = base, horodatage, stats

    @classmethod
    def from_crawler(cls, crawler):
        cfg = crawler.settings.get("VIGIE_CFG")
        return cls(Base(cfg.base_donnees), stats=crawler.stats)

    def close_spider(self, spider=None):
        self.base.fermer()

    def process_item(self, item, spider=None):
        genre, objet = item["genre"], item["objet"]
        if genre == "annonce":
            self.base.enregistrer_annonce(objet, self.horodatage())
        elif genre == "partenaire":
            self.base.enregistrer_partenaire(objet, self.horodatage())
        elif genre == "controle":
            self.base.enregistrer_controle(objet)
        if self.stats:
            self.stats.inc_value(f"vigie/{genre}s_enregistres")
        return item
