"""Écriture du rapport (HTML + Markdown) et des miniatures des captures."""
import html
import os
from datetime import datetime
from pathlib import Path

LARGEUR_MINIATURE = 320


def miniature(capture, dossier):
    """Copie réduite de la capture (JPEG, 320 px de large). None si Pillow ou le fichier manque."""
    if not capture or not Path(capture).exists():
        return None
    sortie = Path(dossier) / (Path(capture).stem + ".jpg")
    if sortie.exists() and sortie.stat().st_mtime >= Path(capture).stat().st_mtime:
        return sortie
    try:
        from PIL import Image
        with Image.open(capture) as im:
            im = im.convert("RGB")
            im.thumbnail((LARGEUR_MINIATURE, LARGEUR_MINIATURE * 4))
            sortie.parent.mkdir(parents=True, exist_ok=True)
            im.save(sortie, "JPEG", quality=80)
        return sortie
    except Exception:
        return None


def credit(c):
    """Mention de crédit enregistrée (Mission 4), ou reconstruite à partir des champs."""
    if c.get("credit"):
        return c["credit"]
    titre = (c.get("titre") or "").removeprefix("File:").rsplit(".", 1)[0]
    lic = c.get("licence") or "licence inconnue"
    if c.get("url_licence"):
        lic += f" ({c['url_licence']})"
    return f"« {titre} », {c.get('auteur') or 'auteur inconnu'}, {lic}, via Wikimedia Commons : {c.get('page_commons')}"


def _date(execution):
    return (execution or {}).get("debut") or datetime.now().isoformat(timespec="seconds")


def markdown(d):
    e = d["execution"] or {}
    L = [f"# Vigie Wouri Marketplace : rapport du {_date(e)[:16].replace('T', ' ')}", ""]
    L += ["## Volumes", "", "| Élément | Nombre |", "|---|---|"]
    L += [f"| {k} | {v} |" for k, v in d["compteurs"].items()]
    if d["statuts_prix"]:
        L += ["", "Prix vérifiés : " + ", ".join(f"{k} {v}" for k, v in sorted(d["statuts_prix"].items()))]
    L += ["", f"## Annonces signalées ({len({s['annonce'] for s in d['signalees']})})", ""]
    if d["signalees"]:
        L += ["| Annonce | Motif | Détail | Partenaire | Capture |", "|---|---|---|---|---|"]
        L += [f"| {s['annonce']} | {s['type']} | {s['detail']} | {s.get('partenaire') or ''} | "
              f"{s.get('capture') or 'absente'} |" for s in d["signalees"]]
    else:
        L += ["Aucune annonce signalée."]
    L += ["", f"## Photos contenant une position GPS ({len(d['gps'])})", ""]
    if d["gps"]:
        L += ["| Annonce | Partenaire | Latitude | Longitude | Appareil |", "|---|---|---|---|---|"]
        L += [f"| {g['annonce']} | {g.get('partenaire') or ''} | {g['latitude']:.5f} | {g['longitude']:.5f} | "
              f"{g.get('appareil') or ''} |" for g in d["gps"]]
    else:
        L += ["Aucune photo avec position GPS."]
    L += ["", f"## Images Wikimedia Commons retenues ({len(d['commons'])})", ""]
    L += [f"- {credit(c)}" for c in d["commons"]] or ["Aucune (lancer `python -m vigie --commons`)."]
    L += ["", "## Exécution", "", "| Étape | Statut | Durée (s) | Message |", "|---|---|---|---|"]
    L += [f"| {x['etape']} | {x['statut']} | {x['duree_s']:.1f} | {(x.get('message') or '').replace('|', '/')} |"
          for x in d["etapes"]]
    erreurs = [x for x in d["etapes"] if x["statut"] != "ok"]
    L += ["", f"Erreurs : {len(erreurs)}" + ("" if not erreurs else " : " + ", ".join(x["etape"] for x in erreurs))]
    return "\n".join(L) + "\n"


def _h(x):
    return html.escape(str(x if x is not None else ""))


def page_html(d, dossier_rapport):
    e = d["execution"] or {}
    mini = Path(dossier_rapport) / "miniatures"
    css = ("body{font-family:system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#1d2433}"
           "table{border-collapse:collapse;width:100%;margin:.5rem 0 1.5rem}td,th{border:1px solid #d8dce4;"
           "padding:.35rem .5rem;text-align:left;vertical-align:top}th{background:#eef1f6}img{max-width:320px}"
           ".ko{color:#b3261e;font-weight:600}.ok{color:#1b6e3a}")
    h = [f"<!doctype html><html lang='fr'><head><meta charset='utf-8'><title>Rapport Vigie</title>"
         f"<style>{css}</style></head><body>",
         f"<h1>Vigie Wouri Marketplace : rapport du {_h(_date(e)[:16].replace('T', ' '))}</h1>",
         "<h2>Volumes</h2><table><tr><th>Élément</th><th>Nombre</th></tr>"]
    h += [f"<tr><td>{_h(k)}</td><td>{_h(v)}</td></tr>" for k, v in d["compteurs"].items()]
    h += ["</table>"]
    if d["statuts_prix"]:
        h += ["<p>Prix vérifiés : " + _h(", ".join(f"{k} {v}" for k, v in sorted(d["statuts_prix"].items()))) + "</p>"]
    h += [f"<h2>Annonces signalées ({len({s['annonce'] for s in d['signalees']})})</h2>"]
    if d["signalees"]:
        h += ["<table><tr><th>Annonce</th><th>Motif</th><th>Détail</th><th>Partenaire</th><th>Capture</th></tr>"]
        for s in d["signalees"]:
            m = miniature(s.get("capture"), mini)
            img = (f"<img src='{_h(os.path.relpath(m, dossier_rapport))}' alt='capture {_h(s['annonce'])}'>"
                   if m else "capture absente")
            h += [f"<tr><td>{_h(s['annonce'])}<br>{_h(s.get('titre'))}</td><td>{_h(s['type'])}</td>"
                  f"<td>{_h(s['detail'])}</td><td>{_h(s.get('partenaire'))}</td><td>{img}</td></tr>"]
        h += ["</table>"]
    else:
        h += ["<p>Aucune annonce signalée.</p>"]
    h += [f"<h2>Photos contenant une position GPS ({len(d['gps'])})</h2>"]
    if d["gps"]:
        h += ["<table><tr><th>Annonce</th><th>Partenaire</th><th>Latitude</th><th>Longitude</th><th>Appareil</th></tr>"]
        h += [f"<tr><td>{_h(g['annonce'])}</td><td>{_h(g.get('partenaire'))}</td><td>{g['latitude']:.5f}</td>"
              f"<td>{g['longitude']:.5f}</td><td>{_h(g.get('appareil'))}</td></tr>" for g in d["gps"]]
        h += ["</table>"]
    else:
        h += ["<p>Aucune photo avec position GPS.</p>"]
    h += [f"<h2>Images Wikimedia Commons retenues ({len(d['commons'])})</h2>"]
    h += (["<ul>"] + [f"<li>{_h(credit(c))}</li>" for c in d["commons"]] + ["</ul>"]) if d["commons"] else \
         ["<p>Aucune (lancer <code>python -m vigie --commons</code>).</p>"]
    h += ["<h2>Exécution</h2><table><tr><th>Étape</th><th>Statut</th><th>Durée (s)</th><th>Message</th></tr>"]
    h += [f"<tr><td>{_h(x['etape'])}</td><td class='{'ok' if x['statut'] == 'ok' else 'ko'}'>{_h(x['statut'])}</td>"
          f"<td>{x['duree_s']:.1f}</td><td>{_h(x.get('message'))}</td></tr>" for x in d["etapes"]]
    h += ["</table></body></html>"]
    return "\n".join(h)


def ecrire(d, dossier="data/rapports"):
    """Écrit rapport-AAAA-MM-JJ_HHMM.html et .md, et renvoie leurs chemins."""
    dossier = Path(dossier)
    dossier.mkdir(parents=True, exist_ok=True)
    nom = "rapport-" + _date(d["execution"])[:16].replace("T", "_").replace(":", "")
    chemin_html, chemin_md = dossier / f"{nom}.html", dossier / f"{nom}.md"
    chemin_html.write_text(page_html(d, dossier), encoding="utf-8")
    chemin_md.write_text(markdown(d), encoding="utf-8")
    return chemin_html, chemin_md
