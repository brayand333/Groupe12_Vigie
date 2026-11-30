"""Analyse du HTML de Wouri Marketplace : fonctions pures (parsel), sans réseau, testables sur des pages enregistrées.

Elles renvoient des dictionnaires bruts. C'est le modèle Pydantic (modeles.py) qui décide si l'annonce est valide :
ici, une information absente donne None, jamais une exception.
"""
import json
import re
from urllib.parse import urljoin, urlsplit

LARGEUR_DANS_URL = re.compile(r"-(\d{2,5})\.(?:jpe?g|png|webp)$", re.I)


def texte(sel, xpath):
    """Premier texte trouvé, espaces normalisés (y compris insécables), ou None."""
    v = sel.xpath(f"normalize-space({xpath})").get()
    v = re.sub(r"[\s\u202f\u00a0]+", " ", v or "").strip()
    return v or None


def entier(valeur):
    """'24 000 FCFA' (avec espace insécable fine) -> 24000. None si aucun chiffre."""
    chiffres = re.sub(r"\D", "", str(valeur or ""))
    return int(chiffres) if chiffres else None


def chemin(url):
    """Chemin et requête d'une adresse : clé d'une page dans la table controles."""
    p = urlsplit(url)
    return p.path + (f"?{p.query}" if p.query else "")


def largeur_url(url):
    m = LARGEUR_DANS_URL.search(urlsplit(url).path)
    return int(m.group(1)) if m else None


def lire_srcset(srcset, base):
    """'/a-400.jpg 400w, /a-800.jpg 800w' -> [(url absolue, 400), ...]."""
    sortie = []
    for part in (srcset or "").split(","):
        morceaux = part.split()
        if not morceaux:
            continue
        url = urljoin(base, morceaux[0])
        largeur = int(morceaux[1][:-1]) if len(morceaux) > 1 and re.fullmatch(r"\d+w", morceaux[1]) else largeur_url(url)
        sortie.append((url, largeur))
    return sortie


def jeton_meta(sel):
    """Jeton du <meta name="wouri-controle"> et code de groupe annoncé par la page. Le canvas n'est pas lu ici."""
    m = sel.css('meta[name="wouri-controle"]')
    if not m:
        return None
    return {"jeton": (m.attrib.get("content") or "").strip(), "groupe": m.attrib.get("data-groupe")}


def _photos(couples, origine):
    return [{"url": u, "largeur": w, "origine": origine} for u, w in couples]


def _dedoublonner(photos):
    vues, sortie = set(), []
    for p in photos:
        if p["url"] not in vues:
            vues.add(p["url"])
            sortie.append(p)
    return sortie


# --- pages de liste ---------------------------------------------------------------------------------------------
def analyser_liste(sel, url):
    cartes = []
    for c in sel.css("li.carte[data-id]"):
        lien = c.css("h2 a")
        cartes.append({
            "id": c.attrib["data-id"],
            "url": urljoin(url, lien.attrib["href"]) if lien and lien.attrib.get("href") else None,
            "titre": texte(c, "string(.//h2)"),
            "prix": entier(texte(c, "string(.//p[@class='prix'])")),
            "vendeur": texte(c, "string(.//p[@class='vendeur'])"),
            "miniature": urljoin(url, c.css("img::attr(src)").get()) if c.css("img") else None,
        })
    suivante = sel.css('a[rel="next"]::attr(href)').get()
    total = re.search(r"(\d+) annonces", texte(sel, "string(//p[@class='resultats'])") or "")
    return {"cartes": cartes, "suivante": urljoin(url, suivante) if suivante else None,
            "total_annonces": int(total.group(1)) if total else None, "controle": jeton_meta(sel)}


def liens_partenaires(sel, url):
    """Adresses des pages partenaires, dans l'ordre, sans doublon."""
    vus = []
    for h in sel.css('a[href^="/partenaire/"]::attr(href)').getall():
        u = urljoin(url, h)
        if u not in vus:
            vus.append(u)
    return vus


# --- fiche d'une annonce ----------------------------------------------------------------------------------------
def _json_ld(sel):
    for brut in sel.css('script[type="application/ld+json"]::text').getall():
        try:
            d = json.loads(brut)
        except ValueError:
            continue
        if isinstance(d, dict) and d.get("@type") == "Product":
            return d
    return {}


def analyser_fiche(sel, url):
    ld = _json_ld(sel)
    offre = ld.get("offers") if isinstance(ld.get("offers"), dict) else {}
    vendeur_ld = offre.get("seller") if isinstance(offre.get("seller"), dict) else {}
    article = sel.css("article.annonce")

    def ligne(libelle):   # <tr><th>ISBN</th><td>…</td></tr>
        return texte(sel, f"string(//table[@class='details']//tr[th='{libelle}']/td)")

    lien = article.css("p.vendeur a")
    ville = re.search(r"\(([^)]+)\)\s*$", texte(article, "string(.//p[@class='vendeur'])") or "")
    prix_visible = entier(texte(article, "string(.//p[@class='prix'])"))
    etat_visible = re.sub(r"^État\s*:\s*", "", texte(article, "string(.//p[@class='etat'])") or "")

    photos = []
    principale = article.css("img.photo-principale")
    if principale:
        photos += _photos(lire_srcset(principale.attrib.get("srcset"), url), "fiche")
        if principale.attrib.get("src"):
            src = urljoin(url, principale.attrib["src"])
            photos += _photos([(src, largeur_url(src))], "fiche")
    if ld.get("image"):
        img = urljoin(url, str(ld["image"]))
        photos += _photos([(img, largeur_url(img))], "json-ld")

    galerie = article.css("div.galerie-suite")
    return {
        "id": article.attrib.get("data-id") or ld.get("sku") or ligne("Référence"),
        "url": url,
        "titre": texte(article, "string(.//h1)") or ld.get("name"),
        "auteur": texte(article, "string(.//p[@class='auteur'])"),
        "isbn": ld.get("isbn") or ligne("ISBN"),
        "prix": offre.get("price") if offre.get("price") is not None else prix_visible,
        "prix_visible": prix_visible,
        "devise": offre.get("priceCurrency") or "XAF",
        "etat": offre.get("itemCondition") or etat_visible or None,
        "partenaire": vendeur_ld.get("name") or (texte(lien, "string(.)") if lien else None),
        "partenaire_slug": lien.attrib["href"].rstrip("/").rsplit("/", 1)[-1] if lien else None,
        "partenaire_url": urljoin(url, lien.attrib["href"]) if lien else None,
        "ville": ville.group(1) if ville else None,
        "publiee_le": ligne("Publiée le"),
        "description": texte(article, "string(.//p[@class='description'])"),
        "nb_photos_galerie": int(galerie.attrib["data-nb"]) if galerie and (galerie.attrib.get("data-nb") or "").isdigit() else 0,
        "bandeau": bool(article.css("canvas.bandeau")),     # présence seulement : le prix du bandeau se lit sur la capture
        "photos": _dedoublonner(photos),
        "controle": jeton_meta(sel),
        "json_ld_present": bool(ld),
    }


# --- page d'un partenaire ---------------------------------------------------------------------------------------
def analyser_partenaire(sel, url):
    sec = sel.css("section.partenaire")
    adresse = texte(sec, "string(.//p[@class='adresse'])") or ""
    quartier, _, ville = adresse.rpartition(",")
    depuis = re.search(r"(\d{4}-\d{2}-\d{2})", texte(sec, "string(.//p[@class='depuis'])") or "")
    paragraphes = [texte(p, "string(.)") for p in sec.xpath("./p[not(@class)]")]
    photos = []
    for fig in sec.css("div.photos-ville figure"):
        img = fig.css("img")
        if not img:
            continue
        couples = lire_srcset(img.attrib.get("srcset"), url) or [(urljoin(url, img.attrib.get("src", "")), None)]
        legende = texte(fig, "string(.//figcaption)")
        photos += [{"url": u, "largeur": w, "origine": "ville", "legende": legende} for u, w in couples]
    return {
        "id": sec.attrib.get("data-id"),
        "slug": urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1],
        "url": url,
        "nom": texte(sec, "string(.//h1)"),
        "ville": (ville or quartier).strip() or None,
        "quartier": quartier.strip() if ville else None,
        "depuis": depuis.group(1) if depuis else None,
        "description": next((p for p in paragraphes if p), None),
        "nb_annonces_affiche": entier(texte(sec, "string(.//p[@class='nb-annonces'])")),
        "photos": photos,
        "controle": jeton_meta(sel),
    }
