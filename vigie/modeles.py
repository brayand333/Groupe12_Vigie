"""Modèles Pydantic : ce qu'on accepte (ou rejette) comme annonce valide."""
from datetime import date
from typing import Literal

from pydantic import BaseModel, Field, field_validator


def isbn13_valide(isbn: str) -> bool:
    """Vrai si l'ISBN a 13 chiffres et une clé de contrôle correcte."""
    if len(isbn) != 13 or not isbn.isdigit():
        return False
    somme = sum(int(c) * (1 if i % 2 == 0 else 3) for i, c in enumerate(isbn[:12]))
    return (10 - somme % 10) % 10 == int(isbn[12])


class Annonce(BaseModel):
    sku: str = Field(pattern=r"^A\d{4}$")
    titre: str = Field(min_length=1)
    auteur: str | None = None
    isbn: str
    prix: int = Field(gt=0)
    devise: Literal["XAF"]
    etat: Literal["neuf", "bon état", "usé"]
    partenaire: str = Field(min_length=1)
    publiee_le: date | None = None
    url: str
    jeton: str = Field(pattern=r"^[0-9a-f]{16}$")

    @field_validator("isbn")
    @classmethod
    def controle_isbn(cls, v: str) -> str:
        if not isbn13_valide(v):
            raise ValueError(f"ISBN invalide : {v}")
        return v