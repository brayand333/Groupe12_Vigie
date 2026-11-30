"""Lecture, dans la base, de tout ce que le rapport présente. Une table absente (étape pas encore exécutée)
donne une section vide, jamais une erreur."""
import sqlite3


def _lignes(c, requete, *params):
    c.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in c.execute(requete, params)]
    except sqlite3.OperationalError:
        return []
    finally:
        c.row_factory = None


def _nombre(c, requete):
    try:
        return c.execute(requete).fetchone()[0]
    except sqlite3.OperationalError:
        return 0


def lire(c, execution=None):
    """Dictionnaire des données du rapport. `execution` : identifiant dans la table executions (sinon la
    dernière)."""
    if execution is None:
        e = _lignes(c, "SELECT * FROM executions ORDER BY id DESC LIMIT 1")
    else:
        e = _lignes(c, "SELECT * FROM executions WHERE id=?", execution)
    execution = e[0] if e else None
    etapes = _lignes(c, "SELECT * FROM etapes WHERE execution=? ORDER BY rowid", execution["id"]) if execution else []
    return {
        "execution": execution,
        "etapes": etapes,
        "compteurs": {
            "annonces": _nombre(c, "SELECT COUNT(*) FROM annonces"),
            "partenaires": _nombre(c, "SELECT COUNT(*) FROM partenaires"),
            "photos référencées": _nombre(c, "SELECT COUNT(*) FROM photos"),
            "images téléchargées": _nombre(c, "SELECT COUNT(*) FROM images_telechargees WHERE chemin IS NOT NULL"),
            "captures": _nombre(c, "SELECT COUNT(DISTINCT annonce) FROM captures"),
            "prix vérifiés": _nombre(c, "SELECT COUNT(*) FROM verifications"),
            "jetons de contrôle": _nombre(c, "SELECT COUNT(*) FROM controles"),
            "images Commons": _nombre(c, "SELECT COUNT(*) FROM commons_images"),
        },
        "statuts_prix": dict(c.execute("SELECT statut, COUNT(*) FROM verifications GROUP BY statut").fetchall())
        if _nombre(c, "SELECT COUNT(*) FROM verifications") else {},
        "signalees": _lignes(c, """
            SELECT s.annonce, s.type, s.detail, a.titre, a.partenaire, a.prix,
                   (SELECT chemin FROM captures k WHERE k.annonce = s.annonce ORDER BY date DESC LIMIT 1) AS capture
            FROM suspicions s LEFT JOIN annonces a ON a.id = s.annonce
            ORDER BY s.type, s.annonce"""),
        "gps": _lignes(c, """
            SELECT i.annonce, a.partenaire, i.latitude, i.longitude, i.appareil, i.url
            FROM images_telechargees i LEFT JOIN annonces a ON a.id = i.annonce
            WHERE i.latitude IS NOT NULL AND i.longitude IS NOT NULL
            GROUP BY i.annonce, i.latitude, i.longitude
            ORDER BY i.annonce"""),
        "commons": _lignes(c, "SELECT * FROM commons_images ORDER BY titre"),
    }
