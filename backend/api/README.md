# L'API Cétolog

FastAPI + CetaceaNet en ONNX, sans torch. Elle reprend le service de
[CetaMatch](https://github.com/The-Dolphin-Project/cetamatch) (The Dolphin
Project, licence MIT) : ses endpoints, un catalogue en Postgres + pgvector,
une clé API, une image Docker. Elle ne reprend ni son modèle (finFindR,
≈ 7 % au rang 1) ni son prétraitement (300 px, normalisation 0,5).

Les sessions de matching (sorties, candidats, décisions) viendront ensuite.

## Les endpoints

| Méthode | Chemin | Clé | Rôle |
|---|---|---|---|
| `GET` | `/health` | non | santé : modèle chargé, base joignable, taille du catalogue (sonde Clever) |
| `POST` | `/embed` | `X-API-Key` | photos JPEG/PNG (multipart, champ `files`, 20 au plus, 20 Mo chacune) → une empreinte de 688 nombres, de norme 1, par photo |
| `POST` | `/identify?top_n=10` | `X-API-Key` | mêmes photos → pour chacune, les `top_n` dauphins les plus proches (1 à 50) |
| `POST` | `/catalogue` | `X-API-Key` | une photo (`file`) d'un dauphin connu (`individual`, `side` D ou G) → ajoutée au catalogue, `201` |
| `GET` | `/catalogue?limit=100&offset=0` | `X-API-Key` | les photos du catalogue, et leur nombre (`total`) |
| `GET` | `/catalogue/{photo_id}` | `X-API-Key` | une photo du catalogue |
| `DELETE` | `/catalogue/{photo_id}` | `X-API-Key` | retire la photo et son empreinte |

Réponse de `/embed` :

```json
{
  "model": "cetaceanet/v0",
  "dimension": 688,
  "embeddings": [{"filename": "D_TUTR0025_….jpg", "embedding": [0.012, -0.034, …]}]
}
```

Réponse de `/identify` : le meilleur cosinus de chaque dauphin, tous côtés
confondus, et la photo du catalogue qui le donne. À score égal, par code.

```json
{
  "model": "cetaceanet/v0",
  "results": [{
    "filename": "sortie_0412.jpg",
    "matches": [
      {"individual": "TUTR0025", "score": 0.81, "photo_id": 412, "side": "D",
       "original_filename": "DD_TUTR0025_….jpg"}
    ]
  }]
}
```

Codes d'erreur : `401` clé absente ou fausse, `404` photo introuvable, `409`
photo déjà au catalogue (même sha256 ; `detail.photo_id` donne la photo
existante), `413` trop de photos ou photo trop lourde, `415` ni JPEG ni PNG,
`422` photo illisible ou paramètre invalide, `503` pas de base
(`DATABASE_URL`).

Doc interactive : `/docs`.

## Le modèle

[`cetaceanet/v0/cetaceanet.onnx`](https://huggingface.co/mandresyandri/cetolog-stagging-ml/blob/main/cetaceanet/v0/cetaceanet.onnx),
exporté par Mandresy, téléchargé depuis le Hub et vérifié (SHA-256) au démarrage.

**Le graphe contient déjà la normalisation ImageNet et la moyenne photo +
miroir : il attend des pixels entre 0 et 1, sans normalisation.** Normaliser
avant l'appel donne des empreintes fausses, sans erreur. Le prétraitement est
dans [`modele.py`](modele.py) : RGB, carré 768 x 768 bicubique, `/ 255`.

Une photo à la fois : sur CPU, les lots doublent la RAM sans aller plus vite.

## Le catalogue

Les tables `individuals` et `photos` de [`backend/models.py`](../models.py),
plus `embeddings` : une empreinte (`vector(688)`, pgvector) par photo et par
modèle. Migration : `backend/alembic/versions/a3c9e1f2b7d4_…`.

Recherche exacte, **sans index** (voir les mesures plus bas) :

- l'ivfflat de CetaMatch (`lists = 100`, `probes = 1` par défaut) ne lit
  qu'environ 1 % des empreintes et peut rater le bon dauphin sans erreur ; il
  doit aussi être construit une fois les données chargées ;
- si la recherche devient lente, ajouter un index HNSW (`vector_cosine_ops`)
  par une migration, et chercher d'abord les ~200 photos les plus proches
  avant de garder le meilleur score par dauphin. Mesurer d'abord son rappel
  sur de vraies empreintes, et monter `hnsw.ef_search` au moins au `LIMIT` de
  la requête : avec la valeur par défaut (40), « les 200 plus proches » n'en
  renvoie que 40.

[`charger_catalogue.py`](charger_catalogue.py) remplit la base depuis les
empreintes déjà calculées (`data/derived/embeddings/catalogue/<livraison>/`) :
aucune photo n'est relue, et le relancer ne change rien.

**À corriger à la source** : dans `2026-11-06_catalogue_tt`, 6 fichiers
(même sha256) sont rangés sous deux dauphins différents. Le chargement les
garde tous les deux, et le signale.

## Mesures

Le 17 décembre 2026, en local (Docker, 2 CPU, 1 Go) :

| | |
|---|---|
| Parité avec `cetaceanet.npy` (PyTorch) | cosinus 1,00000 sur 570 photos |
| Vitesse | ≈ 1,5 s / photo, presque tout pour l'empreinte ; ≈ 30 s pour 20 photos |
| RAM du conteneur | ≈ 735 Mo après la 1re requête, 810 Mo au plus avec 20 photos : 1 Go suffit |
| `/identify` sur 377 photos d'historique | top 10 identique à numpy pour 376 photos ; la 377e : deux dauphins à score égal, départagés par code |
| Rang du bon dauphin (287 photos notées de `2026-10-29_miraceti`) | 185 au rang 1, 253 dans le top 10 ; hors ligne 184 et 253 (hors ligne, les photos quasi identiques sont écartées) |

Recherche dans le catalogue (Postgres, sans index) :

| Photos au catalogue | Recherche exacte, par photo |
|---|---|
| 2 457 (aujourd'hui) | ≈ 60 ms |
| 100 000 (vecteurs synthétiques) | ≈ 410 ms |

Le temps croît linéairement : 100 ms vers 20 000 à 25 000 photos. Le même
test avec un index HNSW : 13 à 28 ms, mais 18 à 51 % seulement du vrai top 10.

## Variables d'environnement

| Variable | Rôle |
|---|---|
| `API_KEY` | clé exigée par toutes les routes sauf `/health`. **Obligatoire** : sans elle, l'API refuse de démarrer |
| `API_SANS_CLE=1` | en local seulement : démarrer sans clé |
| `DATABASE_URL` | la base du catalogue (`postgresql://…`). Sans elle, `/embed` marche, le reste répond `503` |
| `CORS_ORIGINS` | origines autorisées, séparées par des virgules (aucune par défaut) |
| `ONNX_THREADS` | threads de calcul (tous les cœurs par défaut ; 2 dans l'image Docker) |
| `MODELE_ONNX` | chemin d'un fichier ONNX local, au lieu du Hub |
| `MODELE_SHA256` | empreinte attendue, pour une autre version du modèle |

## En local

Avec Docker (l'API et sa base), depuis la racine du dépôt :

```bash
export API_KEY=cle-locale
docker compose -f backend/api/compose.yaml up -d --build
docker compose -f backend/api/compose.yaml run --rm api sh -c "cd backend && alembic upgrade head"

# Le catalogue, depuis la machine : les empreintes sont dans data/, hors de l'image
DATABASE_URL=postgresql://cetolog:cetolog@localhost:5433/cetolog \
    uv run --group api python -m backend.api.charger_catalogue

curl http://localhost:8080/health
curl -H "X-API-Key: $API_KEY" -F "files=@photo.jpg" "http://localhost:8080/identify?top_n=10"
```

`API_PORT=8082` si le port 8080 est pris. La base écoute sur
`localhost:5433` (mot de passe local, jamais celui de Clever). Pour tout
arrêter : `docker compose -f backend/api/compose.yaml down`.

Sans Docker, l'API seule :
`API_KEY=cle-locale uv run --group api uvicorn backend.api.main:app --port 8000`
(ajouter `DATABASE_URL` pour le catalogue).

Tests :

```bash
uv run --group api pytest tests/test_api.py      # sans modèle, sans base
TEST_DATABASE_URL=postgresql://cetolog:cetolog@localhost:5433/cetolog \
    uv run --group api pytest tests/test_catalogue.py   # le SQL, sur une base de test créée puis supprimée
```

## Sur Clever Cloud

Application Docker, construite depuis la racine du dépôt avec
[`Dockerfile`](Dockerfile). Variables : `CC_DOCKERFILE=backend/api/Dockerfile`,
`API_KEY`, `CORS_ORIGINS`, `DATABASE_URL` (la valeur de
`POSTGRESQL_ADDON_URI` de l'add-on PostgreSQL).

Avant : vérifier que l'extension `vector` est disponible sur l'add-on
(`CREATE EXTENSION vector` est dans la migration), puis lancer la migration et
le chargement contre la base Clever.
