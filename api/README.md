# api

L'API FastAPI de la chaîne ML, en un fichier : `main.py`. Elle reçoit une photo et renvoie son empreinte, calculée par [`dorsalmatch`](../dorsalmatch/README.md). Elle n'a besoin ni du bucket ni d'un `.env`.

## Lancer

Depuis la racine du dépôt :

```bash
docker compose up --build
```

Le premier démarrage télécharge les poids de CetaceaNet (environ 850 Mo), gardés ensuite dans un volume Docker. L'API est prête quand `/health` répond.

## Appeler

```bash
curl -F "file=@photo.jpg" http://localhost:8001/embed
```

```json
{"model": "cetaceanet", "dimension": 688, "embedding": [0.012, ...]}
```

| Route | Rôle |
|---|---|
| `POST /embed` | L'empreinte d'une photo, vecteur de norme 1. 400 si elle est illisible, 413 au-delà de 20 Mo |
| `GET /health` | L'API est prête, et le nom du modèle |

La page http://localhost:8001/docs permet d'envoyer une photo depuis le navigateur.

La photo est utilisée telle quelle, sans détourage ni rotation EXIF, comme pour les empreintes du catalogue : elles sont donc comparables.

## Arrêter

```bash
docker compose down
```

Ajouter `-v` efface aussi les poids téléchargés.

## Tester

Sans poids ni Docker. Les tests sont ignorés si le groupe `api` n'est pas installé, comme dans la CI :

```bash
uv run --group api pytest -q tests/test_api.py
```

## Limites

- **Pas d'authentification** : l'API n'est joignable que depuis la machine qui la lance. À ajouter avant toute mise en ligne.
- Calcul sur CPU : l'image installe torch sans CUDA, aux versions de `uv.lock`.
