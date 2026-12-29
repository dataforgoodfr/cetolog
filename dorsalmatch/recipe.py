"""Lit la recette : quel modèle, avec quels réglages."""

from __future__ import annotations

from pathlib import Path

import yaml
from pydantic import BaseModel, ConfigDict, Field, PositiveInt

PROD_RECIPE = Path(__file__).with_name("recipe.yaml")


class Recipe(BaseModel):
    """Les champs de `recipe.yaml`, où chacun est expliqué."""

    # Refuse un champ inconnu ; la recette ne change plus une fois lue
    model_config = ConfigDict(extra="forbid", frozen=True)

    version: str
    model: str
    repo: str
    file: str
    sha256: str = Field(pattern="^[0-9a-f]{64}$")
    image_size: PositiveInt
    dimension: PositiveInt
    top: PositiveInt


def load_recipe(path: str | Path = PROD_RECIPE) -> Recipe:
    """La recette du fichier. L'erreur nomme chaque champ manquant ou invalide."""
    return Recipe.model_validate(yaml.safe_load(Path(path).read_text("utf-8")))
