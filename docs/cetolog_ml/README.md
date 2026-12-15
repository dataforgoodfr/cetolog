# Le ML de Cétolog

Une photo de nageoire dorsale devient une **empreinte** (688 nombres, CetaceaNet). On la compare au catalogue par **cosinus**, puis on garde les 10 dauphins les plus proches. **Le ML propose, Miraceti décide.**

![La chaîne ML](../assets/dorsalmatch.png)

L'API de la lib (`Embedder`, `search`, `evaluate`, `Segmenter`) et les pièges des poids : [dorsalmatch/README.md](../../dorsalmatch/README.md).

## Les étapes et leur code

| Étape | Sortie | Code |
|---|---|---|
| Détourage (optionnel) | La dorsale sur fond blanc | [`segmenter.py`](../../dorsalmatch/segmenter.py) |
| Prétraitement + modèle | Une empreinte de norme 1 (moyenne photo + miroir) | [`embedder.py`](../../dorsalmatch/embedder.py), [`models/`](../../dorsalmatch/models) |
| Recherche k-NN exacte | Les photos du catalogue les plus proches, avec leur cosinus | [`match.py`](../../dorsalmatch/match.py) |
| Top 10 | Les 10 dauphins par individu d'un best-of | [`propositions.py`](../../dorsalmatch/propositions.py) |
| Explications | Les zones des deux photos qui font le score | [`explain.py`](../../dorsalmatch/explain.py) |

Modèles branchés : `cetaceanet` (la référence), `miewid`, `megadescriptor`.

## Les commandes

```bash
uv run --group ml python -m dorsalmatch.explanations          # 25 paires expliquées dans data/derived/explications/
uv run --group notebook python -m dorsalmatch.similarities    # seuil « nouveau dauphin » dans data/derived/similarites/
uv run python -m review.app                                # inspecter les erreurs : review/README.md
```

La mesure de référence est [`notebooks/baseline_ml.ipynb`](../../notebooks/baseline_ml.ipynb) : il reconstruit l'historique à partir du catalogue (bon dauphin au rang 1, dans le top 10, ou hors du top 10).

## Ce qu'il faut savoir

- **Le score n'est pas une probabilité.** Il classe les candidats d'un même individu ; plus un individu a de photos, plus son meilleur score monte.
- **C'est l'index, pas le modèle, qui donne le nom du dauphin** : ligne N de `photos.csv` = empreinte N du `.npy`.
- **Une gauche se cherche directement dans les droites.** Le miroir sert seulement à calculer l'empreinte : les 612 dauphins qui n'ont qu'un côté au catalogue restent trouvables.
- **Changer le prétraitement oblige à tout recalculer** (les trois jeux). `storage push` n'écrase jamais : supprimer d'abord l'ancien `derived/embeddings/` dans le bucket, jamais `raw/`.
- **Déjà essayé :** le re-ranking (query expansion, k-reciprocal) n'améliorait pas le top-1 (68 % sans, 65 à 66 % avec), il a été retiré. Sur les photos entières, aucun seuil ne sépare bien dauphins connus et nouveaux.

## Pistes restantes

Re-ranking par points d'intérêt (ALIKED, LightGlue), détection des nouveaux individus, ajout d'une photo validée à l'index, réentraînement seulement si besoin.
