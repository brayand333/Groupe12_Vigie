from vigie.collecte import USER_AGENT as UA_VIGIE

BOT_NAME = "vigie"
SPIDER_MODULES = ["collecte_scrapy.spiders"]
NEWSPIDER_MODULE = "collecte_scrapy.spiders"

USER_AGENT = UA_VIGIE            # VigieWouri/1.0 (+G03; courriel)
ROBOTSTXT_OBEY = True            # le robots.txt est lu avant la première page
DOWNLOAD_DELAY = 1               # Crawl-delay observé ; le spider relit la vraie valeur
DOWNLOAD_DELAY_JITTER = 0         # pas de variation aléatoire du délai
CONCURRENT_REQUESTS = 1
CONCURRENT_REQUESTS_PER_DOMAIN = 1
DOWNLOAD_TIMEOUT = 30
RETRY_ENABLED = True
RETRY_HTTP_CODES = [500, 502, 504]   # 429 et 503 sont gérés par notre middleware (Retry-After)
RETRY_TIMES = 3
TELNETCONSOLE_ENABLED = False
MEMUSAGE_ENABLED = False

DOWNLOADER_MIDDLEWARES = {
    "collecte_scrapy.middlewares.JournalEtRetryAfter": 560,
}
ITEM_PIPELINES = {
    "collecte_scrapy.pipelines.SqlitePipeline": 300,
}
LOG_LEVEL = "INFO"