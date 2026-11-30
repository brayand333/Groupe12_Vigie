"""Réglages du projet Scrapy. `scrapy crawl wouri` les lit via scrapy.cfg ; la configuration vient de .env
(chemin modifiable avec la variable d'environnement VIGIE_ENV)."""
import os

from vigie.commun import charger, regles

BOT_NAME = "vigie"
SPIDER_MODULES = ["vigie.annonces.araignees"]
NEWSPIDER_MODULE = "vigie.annonces.araignees"

VIGIE_CFG = charger(os.environ.get("VIGIE_ENV", ".env"))
_wouri = regles(VIGIE_CFG)["wouri"]

USER_AGENT = _wouri.user_agent                       # VigieWouri/1.0 (+G12; courriel)
ROBOTSTXT_OBEY = False                               # robots.txt est appliqué par PolitesseMiddleware (Mission 1)
RETRY_ENABLED = False                                # les réessais (429, 503, réseau) sont gérés par PolitesseMiddleware
AUTOTHROTTLE_ENABLED = False
DOWNLOAD_DELAY = 0                                   # le rythme vient de Politesse (délai du .env, Crawl-delay)
CONCURRENT_REQUESTS = _wouri.max_simultanees
CONCURRENT_REQUESTS_PER_DOMAIN = _wouri.max_simultanees
DOWNLOAD_TIMEOUT = 20
COOKIES_ENABLED = False
TELNETCONSOLE_ENABLED = False
REMOTE_CONTROL_ENABLED = False                       # aucun port de contrôle ouvert pendant la collecte
MEMUSAGE_ENABLED = False

DOWNLOADER_MIDDLEWARES = {"vigie.annonces.middleware.PolitesseMiddleware": 100}
ITEM_PIPELINES = {
    "vigie.annonces.pipelines.ValidationPipeline": 100,
    "vigie.annonces.pipelines.SqlitePipeline": 300,
}

TWISTED_REACTOR = "twisted.internet.asyncioreactor.AsyncioSelectorReactor"
LOG_LEVEL = "INFO"
