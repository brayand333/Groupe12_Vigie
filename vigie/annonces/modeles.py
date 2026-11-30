"""Modèles Pydantic : ce qu'une annonce, un partenaire ou un jeton doit respecter pour entrer en base.

Tout ce qui ne passe pas la validation est rejeté et journalisé (table `rejets`), jamais enregistré à moitié.
"""
from datetime import date
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ETATS = ("neuf", "bon état", "usé")


def isbn13_valide(isbn: str) -> bool:
    """13 chiffres et clé de contrôle correcte (poids 1 et 3 en alternance)."""
    if len(isbn) != 13 or not isbn.isdigit():
        return False
    somme = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(isbn[:12]))
    return (10 - somme % 10) % 10 == int(isbn[12])


class Photo(BaseModel):
    model_config = ConfigDict(extra="forbid")
    url: str = Field(min_length=1)
    largeur: int | None = Field(default=None, gt=0, le=10_000)
    origine: str = "fiche"            # liste | fiche | json-ld | galerie (mission 3)


class PhotoVille(Photo):
    """Photo de ville d'une page partenaire : la légende (« origine inconnue ») est conservée."""
    legende: str | None = None


class Annonce(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: str = Field(pattern=r"^[A-Z]\d{3,6}$")
    url: str = Field(min_length=1)
    titre: str = Field(min_length=1, max_length=300)
    auteur: str | None = None
    isbn: str
    prix: int = Field(gt=0, lt=10_000_000)                     # prix saisi, en FCFA
    devise: Literal["XAF"] = "XAF"
    etat: Literal["neuf", "bon état", "usé"]
    partenaire_slug: str = Field(min_length=1)
    partenaire: str = Field(min_length=1)
    ville: str = Field(min_length=1)
    publiee_le: date
    description: str | None = None
    nb_photos_galerie: int = Field(default=0, ge=0, le=50)     # photos chargées par JavaScript (mission 3)
    bandeau: bool = False                                      # un bandeau promotionnel est présent dans la page
    incoherences: str = ""                                     # écarts entre liste, JSON-LD et texte de la fiche
    photos: list[Photo] = Field(min_length=1)

    @field_validator("isbn")
    @classmethod
    def _isbn(cls, v):
        v = v.replace("-", "").replace(" ", "")
        if not isbn13_valide(v):
            raise ValueError(f"ISBN-13 invalide : {v!r}")
        return v

    @field_validator("etat", mode="before")
    @classmethod
    def _etat(cls, v):
        return v.strip().lower() if isinstance(v, str) else v


class Partenaire(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    id: str = Field(pattern=r"^P\d{2,4}$")
    slug: str = Field(min_length=1)
    url: str = Field(min_length=1)
    nom: str = Field(min_length=1)
    ville: str = Field(min_length=1)
    quartier: str | None = None
    depuis: date
    description: str | None = None
    nb_annonces_affiche: int = Field(ge=0)
    photos: list[PhotoVille] = []


class Controle(BaseModel):
    """Jeton de contrôle rencontré : 16 caractères hexadécimaux, propre à une page et à un jour."""
    model_config = ConfigDict(extra="forbid")

    chemin: str = Field(min_length=1)
    jeton: str = Field(pattern=r"^[0-9a-f]{16}$")
    jour: date
    source: Literal["meta-html", "image", "canvas"] = "meta-html"
