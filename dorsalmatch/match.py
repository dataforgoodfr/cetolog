"""Empreintes -> les dauphins les plus ressemblants.

La règle, en une phrase : le score d'un dauphin est celui de sa photo du catalogue
la plus proche de n'importe quelle photo cherchée.

C'est la seule version de cette règle : l'API, la R&D et la mesure de la baseline
passent toutes par `rank`. La changer ici la change en prod.
"""

from __future__ import annotations

from collections.abc import Sequence
from typing import NamedTuple

import numpy as np


class Candidate(NamedTuple):
    dolphin: str
    score: float  # cosinus : 1 pour deux photos identiques
    row: int  # la ligne du catalogue qui donne ce score


def rank(
    photos: np.ndarray,
    catalogue: np.ndarray,
    dolphins: Sequence[str],
    top: int | None = None,
    ignore_above: float | None = None,
) -> list[Candidate]:
    """Les dauphins, du plus au moins ressemblant.

    - `photos` : les empreintes d'un même animal, droites et gauches ensemble ;
    - `catalogue` : les empreintes du catalogue ;
    - `dolphins` : le dauphin de chaque ligne du catalogue ;
    - `top` : combien en garder (tous par défaut) ;
    - `ignore_above` : pour mesurer un modèle, ignorer les photos du catalogue
      presque identiques à la photo cherchée. Jamais en prod.
    """
    # Une ligne par photo cherchée, une colonne par photo du catalogue. Les
    # empreintes sont de norme 1 : le produit scalaire est le cosinus.
    similarities = photos @ catalogue.T
    if ignore_above is not None:
        similarities = np.where(similarities >= ignore_above, -np.inf, similarities)

    # Au-delà de 6 décimales, c'est du bruit de calcul, différent selon la machine
    scores = similarities.max(axis=0).astype(float).round(6).tolist()

    best: dict[str, Candidate] = {}
    for row, (dolphin, score) in enumerate(zip(dolphins, scores, strict=True)):
        if score > (best[dolphin].score if dolphin in best else -np.inf):
            best[dolphin] = Candidate(dolphin, score, row)

    # À score égal, par nom : le classement ne change pas d'un appel à l'autre
    ranking = sorted(best.values(), key=lambda c: (-c.score, c.dolphin))
    return ranking[:top]
