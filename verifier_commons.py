
from vigie.commun.config import charger
from vigie.annonces.base import Base


cfg = charger()
base = Base(cfg.base_donnees)

try:
    total = base.c.execute(
        "SELECT COUNT(*) FROM commons_images"
    ).fetchone()[0]

    auteurs = base.c.execute(
        "SELECT COUNT(*) FROM commons_images WHERE auteur IS NOT NULL AND TRIM(auteur) != ''"
    ).fetchone()[0]

    licences = base.c.execute(
        "SELECT COUNT(*) FROM commons_images WHERE licence IS NOT NULL AND TRIM(licence) != ''"
    ).fetchone()[0]

    descriptions = base.c.execute(
        "SELECT COUNT(*) FROM commons_images WHERE page_commons IS NOT NULL AND TRIM(page_commons) != ''"
    ).fetchone()[0]

    print("\n========== BILAN COMMONS ==========")
    print("Images enregistrées :", total)
    print("Images avec auteur :", auteurs)
    print("Images avec licence :", licences)
    print("Images avec page Commons :", descriptions)
    print("==================================")

finally:
    base.fermer()
