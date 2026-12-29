"""Mesurer un modèle : retrouve-t-il le bon dauphin ?

`score_on_catalogue` est la mesure de référence, celle de la baseline : elle répond
à la vraie question de l'appli. Les autres fonctions servent à explorer.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
from sklearn.neighbors import NearestNeighbors

from dorsalmatch.match import rank

# Au-delà de ce cosinus, c'est la même photo : la retrouver ne prouve rien
SAME_PHOTO = 0.97


def score_on_catalogue(
    photos: pd.DataFrame,
    embeddings: np.ndarray,
    catalogue: pd.DataFrame,
    catalogue_embeddings: np.ndarray,
) -> dict[str, int]:
    """Chaque photo annotée, cherchée dans le catalogue : combien de bien trouvées ?

    `photos` et `catalogue` ont les colonnes `individu` et `cote` (D, G ou vide), et
    une ligne par empreinte. Baseline cetaceanet/v0 sur l'historique : 363 photos,
    dont 247 au rang 1 et 327 dans le top 10 (246 avant : les scores étaient arrondis).
    """
    # Une photo du catalogue sans côté n'est pas un dauphin identifié
    has_side = catalogue["cote"].isin(["D", "G"]).to_numpy()
    catalogue = catalogue[has_side]
    catalogue_embeddings = catalogue_embeddings[has_side]

    ranks = []
    for (_, photo), embedding in zip(photos.iterrows(), embeddings, strict=True):
        # Sans autre photo du même dauphin et du même côté, rien à retrouver
        same_dolphin_and_side = (
            (catalogue["individu"] == photo["individu"])
            & (catalogue["cote"] == photo["cote"])
        ).to_numpy()
        cosines = catalogue_embeddings[same_dolphin_and_side] @ embedding
        if not (cosines < SAME_PHOTO).any():
            continue

        ranking = rank(
            embedding[None],
            catalogue_embeddings,
            catalogue["individu"],
            ignore_above=SAME_PHOTO,
        )
        names = [candidate.dolphin for candidate in ranking]
        ranks.append(names.index(photo["individu"]) + 1)

    return {
        "photos": len(ranks),
        "top-1": sum(position == 1 for position in ranks),
        "top-10": sum(position <= 10 for position in ranks),
    }


# scikit-learn rend 1 - cosinus : on remet le cosinus
def to_results(distances: np.ndarray, indices: np.ndarray) -> list[list[list]]:
    return [
        [
            [int(index), round(1 - float(distance), 3)]
            for index, distance in zip(row_indices, row_distances, strict=True)
        ]
        for row_indices, row_distances in zip(indices, distances, strict=True)
    ]


# Pour chaque ligne de queries, ses k lignes les plus proches de catalogue
def search(queries: np.ndarray, catalogue: np.ndarray, k: int = 10) -> list[list[list]]:
    knn = NearestNeighbors(n_neighbors=min(k, len(catalogue)), metric="cosine").fit(
        catalogue
    )
    return to_results(*knn.kneighbors(queries))


# Pour chaque photo, ses k plus proches autres photos
def neighbors(embeddings: np.ndarray, k: int = 10) -> list[list[list]]:
    knn = NearestNeighbors(
        n_neighbors=min(k, len(embeddings) - 1), metric="cosine"
    ).fit(embeddings)
    return to_results(*knn.kneighbors())  # sans argument : exclut la photo elle-même


# top-k et mAP, sans les photos dont le dauphin n'a pas d'autre photo
def evaluate(
    embeddings: np.ndarray, individuals: np.ndarray
) -> tuple[dict[str, float], int]:
    similarities = embeddings @ embeddings.T
    np.fill_diagonal(similarities, -np.inf)
    ranking = np.argsort(-similarities, axis=1)[:, :-1]

    is_correct = individuals[ranking] == individuals[:, None]
    counted = is_correct.any(axis=1)
    is_correct = is_correct[counted]

    first_correct_rank = is_correct.argmax(axis=1)
    scores = {
        f"top-{k}": round(float((first_correct_rank < k).mean()), 3) for k in (1, 5, 10)
    }

    precision = np.cumsum(is_correct, axis=1) / np.arange(1, is_correct.shape[1] + 1)
    scores["mAP"] = round(
        float(((precision * is_correct).sum(axis=1) / is_correct.sum(axis=1)).mean()), 3
    )
    return scores, int(counted.sum())


# Cosinus des paires même dauphin, puis dauphins différents
def pairs(
    embeddings: np.ndarray, individuals: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    each_pair = np.triu_indices(len(embeddings), k=1)
    cosines = (embeddings @ embeddings.T)[each_pair]
    same_individual = (individuals[:, None] == individuals[None, :])[each_pair]
    return cosines[same_individual], cosines[~same_individual]
