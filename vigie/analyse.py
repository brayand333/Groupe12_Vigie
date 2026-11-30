"""Extraction des champs d'une fiche d'annonce à partir de son HTML."""
import json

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