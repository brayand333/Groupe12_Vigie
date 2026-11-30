"""Extraction des champs d'une fiche d'annonce à partir de son HTML."""
import json
import re
from urllib.parse import urljoin

from lxml import html as lxml_html


def extraire_fiche(texte_html: str, url: str) -> dict:
    """Retourne un dictionnaire prêt à être validé par le modèle Annonce."""
    page = lxml_html.fromstring(texte_html)

    brut = page.xpath('//script[@type="application/ld+json"]/text()')
    donnees = json.loads(brut[0]) if brut else {}
    offre = donnees.get("offers", {})

    jeton = page.xpath('//meta[@name="wouri-controle"]/@content')
    auteur = page.xpath('//p[@class="auteur"]/text()')
    publiee = page.xpath('//th[text()="Publiée le"]/following-sibling::td/text()')

    return {
        "sku": donnees.get("sku"),
        "titre": donnees.get("name"),
        "auteur": auteur[0].strip() if auteur else None,
        "isbn": donnees.get("isbn"),
        "prix": offre.get("price"),
        "devise": offre.get("priceCurrency"),
        "etat": offre.get("itemCondition"),
        "partenaire": offre.get("seller", {}).get("name"),
        "publiee_le": publiee[0].strip() if publiee else None,
        "url": url,
        "jeton": jeton[0] if jeton else None,
    }


def _largeur(url: str, descripteur: str | None = None) -> int | None:
    """Largeur d'une photo : descripteur srcset ('800w') sinon suffixe du nom ('-800.jpg')."""
    if descripteur and descripteur.endswith("w") and descripteur[:-1].isdigit():
        return int(descripteur[:-1])
    m = re.search(r"-(\d+)\.\w+$", url)
    return int(m.group(1)) if m else None


def extraire_photos(texte_html: str, url_page: str) -> list[tuple[str, int | None]]:
    """Adresses de toutes les photos présentes dans le HTML, dans toutes les tailles."""
    page = lxml_html.fromstring(texte_html)
    trouvees: dict[str, int | None] = {}

    balises = page.xpath('//img[contains(@class, "photo-principale") or ancestor::*[contains(@class, "galerie-suite")]]')
    for img in balises:
        src = img.get("src")
        if src:
            trouvees[urljoin(url_page, src)] = _largeur(src)
        for morceau in (img.get("srcset") or "").split(","):
            elements = morceau.split()
            if elements:
                trouvees[urljoin(url_page, elements[0])] = _largeur(
                    elements[0], elements[1] if len(elements) > 1 else None)

    brut = page.xpath('//script[@type="application/ld+json"]/text()')
    if brut:
        image = json.loads(brut[0]).get("image")
        if image:
            trouvees.setdefault(urljoin(url_page, image), _largeur(image))

    return sorted(trouvees.items(), key=lambda p: (p[1] or 0, p[0]))