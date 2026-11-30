"""Lecture de la configuration : fichier .env (jamais versionné) puis variables d'environnement."""
import os, re
from dataclasses import dataclass
from pathlib import Path

PLACEHOLDERS = ("exemple", "example", "votre", "xxx", "changeme", "prenom.nom")


class ConfigInvalide(Exception):
    pass


def lire_env(chemin=".env"):
    valeurs = {}
    p = Path(chemin)
    if p.exists():
        for ligne in p.read_text(encoding="utf-8-sig").splitlines():   # utf-8-sig : tolère le BOM de Windows
            ligne = ligne.strip()
            if ligne and not ligne.startswith("#") and "=" in ligne:
                cle, val = ligne.split("=", 1)
                valeurs[cle.strip()] = val.strip().strip('"').strip("'")
    valeurs.update({k: v for k, v in os.environ.items() if k.startswith("VIGIE_")})
    return valeurs


@dataclass(frozen=True)
class Config:
    groupe: str
    courriel: str
    base_wouri: str
    delai_wouri: float
    base_donnees: str
    mot_de_passe_partenaire: str | None = None
    navigateur: str = "chromium"          # chromium | msedge | chrome (Playwright, channel)

    @property
    def ua_wouri(self):
        return f"VigieWouri/1.0 (+{self.groupe}; {self.courriel})"

    def ua_commons(self, version_client="httpx2"):
        # Politique Wikimedia : nom de l'outil, version et moyen de contact réel.
        return f"VigieWouri/1.0 ({self.courriel}; projet scolaire KEYCE M1, groupe {self.groupe}) {version_client}"


def charger(chemin=".env"):
    v = lire_env(chemin)
    for cle in ("VIGIE_GROUPE", "VIGIE_COURRIEL"):
        if not v.get(cle):
            raise ConfigInvalide(f"Variable {cle} manquante : copiez .env.example en .env et remplissez-le.")
    if not re.fullmatch(r"G\d{2}", v["VIGIE_GROUPE"]):
        raise ConfigInvalide("VIGIE_GROUPE doit ressembler à G12.")
    mail = v["VIGIE_COURRIEL"]
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]+", mail):
        raise ConfigInvalide(f"VIGIE_COURRIEL n'est pas une adresse valide (valeur lue : {mail!r}).")
    trouve = [p for p in PLACEHOLDERS if p in mail.lower()]
    if trouve:
        raise ConfigInvalide(f"VIGIE_COURRIEL ressemble à une valeur d'exemple ({trouve[0]!r} dans {mail!r}) : "
                             "mettez votre vraie adresse dans .env, pas dans .env.example.")
    return Config(groupe=v["VIGIE_GROUPE"], courriel=mail,
                  base_wouri=v.get("VIGIE_BASE_WOURI", "http://127.0.0.1:8000").rstrip("/"),
                  delai_wouri=float(v.get("VIGIE_DELAI_WOURI", "1.2")),
                  base_donnees=v.get("VIGIE_BASE_DONNEES", "data/vigie.sqlite"),
                  mot_de_passe_partenaire=v.get("VIGIE_MOT_DE_PASSE_PARTENAIRE") or None,
                  navigateur=v.get("VIGIE_NAVIGATEUR", "chromium"))
