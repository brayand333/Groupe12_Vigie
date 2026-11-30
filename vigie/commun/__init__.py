from .config import charger, Config, ConfigInvalide
from .journal import Journal
from .politesse import Politesse, RegleSource, Interdit, ErreurRobots, TropDeRequetes, delai_apres_refus
from .client import ClientAsync, ClientSync
import httpx2


def regles(cfg):
    """Les deux sources de la Vigie. Commons : API, au plus 3 requêtes simultanées, robots.txt non applicable
    (c'est la politique d'usage des API Wikimedia qui s'applique, cf. sujet §3.2)."""
    return {
        "wouri": RegleSource("wouri", cfg.base_wouri, cfg.ua_wouri, delai_min=cfg.delai_wouri,
                             max_simultanees=2, respecter_robots=True),
        "commons": RegleSource("commons", "https://commons.wikimedia.org", cfg.ua_commons(f"httpx2/{httpx2.__version__}"), delai_min=0.5,
                               max_simultanees=3, respecter_robots=False),
    }
