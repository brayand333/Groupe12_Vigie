"""Lance la collecte des annonces : python -m vigie.annonces  (équivalent de `scrapy crawl wouri`).

Code de sortie : 0 si au moins une annonce est enregistrée, 1 sinon (la Mission 6 s'en sert pour journaliser l'échec).
"""
import os
import sys

os.environ.setdefault("SCRAPY_SETTINGS_MODULE", "vigie.annonces.reglages")

from scrapy.crawler import CrawlerProcess          # noqa: E402
from scrapy.utils.project import get_project_settings   # noqa: E402

from vigie.annonces.base import Base                # noqa: E402


def main():
    settings = get_project_settings()
    process = CrawlerProcess(settings)
    crawler = process.create_crawler("wouri")
    process.crawl(crawler)
    process.start()
    stats = crawler.stats.get_stats()
    base = Base(settings.get("VIGIE_CFG").base_donnees)
    print("\nRésumé de la collecte")
    for table in ("annonces", "photos", "partenaires", "photos_partenaires", "controles", "rejets"):
        print(f"  {table:<20} {base.compter(table)}")
    print(f"  requêtes réessayées  {stats.get('vigie/reessais', 0)}")
    print(f"  refus robots.txt     {stats.get('vigie/refuses_par_robots', 0)}")
    base.fermer()
    ok = stats.get("finish_reason") == "finished" and stats.get("vigie/annonces_enregistres", 0) > 0
    sys.exit(0 if ok else 1)


if __name__ == "__main__":
    main()
