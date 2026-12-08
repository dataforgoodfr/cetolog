# MLflow sur Clever Cloud

Deux applications Clever distinctes :

| App | Rôle | Runtime |
|---|---|---|
| `cetolog-mlflow-tracking` | Tracking UI, Model Registry, proxy d’artefacts | Python (`ml/tracking/`) |
| `cetolog-ml` | Serve `models:/embedder@production` | Docker (`ml/Dockerfile`) |

Le registre et les artefacts passent par le tracking ; le serve ne lit que
`MLFLOW_TRACKING_URI` et `MODEL_URI`.

## `cetolog-mlflow-tracking`

Application Python qui host le MLflow Tracking Server (pas Docker pour pouvoir monter le FS Bucket qui correspond au [Backend Store](https://mlflow.org/docs/latest/self-hosting/architecture/backend-store/)),
même organisation que `cetolog-web`. Entrypoint :
[`ml/tracking/start.sh`](../../ml/tracking/start.sh).

| Concern | Choix |
|---|---|
| Métadonnées (SQLite) | FS Bucket monté en `mlflow-data/` → `mlflow.db` |
| Artefacts | Cellar `cetolog-s3-dev` pour l'instant, `s3://mlflow` via `--serve-artifacts` |
| Instances | **1 seule** (verrous SQLite locaux au processus) |
| CI | `deploy-mlflow-tracking` seulement si `ml/tracking/**` ou `.github/workflows/ci.yaml` change |

### Setup sur la console 

L'application a été créée directement sur la console:

1. Créer l’app Python `cetolog-mlflow-tracking`, zone = celle du FS Bucket. Fixer l’échelle à **1** instance.
2. Créer un FS Bucket (`mlflow-backend-store`), le lier à l'application, puis le monter en ajoutant la variable d'environnement à l'app:
   - `CC_FS_BUCKET=/mlflow-data:<BUCKET_HOST>`
3. Après le premier déploiement : copier l’URL publique
   `https://app-….cleverapps.io` (depuis l'onglet `Domain names`) dans le `.env` local comme `MLFLOW_TRACKING_URI` pour pouvoir déployer les modèles.

Les variables d'environnement suivantes doivent être ajoutées à `cetolog-mlflow-tracking`:

| Variable | Valeur |
|---|---|
| `CC_APP_FOLDER` | `ml/tracking` |
| `CC_PYTHON_VERSION` | `3.13` |
| `CC_RUN_COMMAND` | `bash start.sh` (cwd = `CC_APP_FOLDER`, donc `ml/tracking`) |
| `PORT` | `9000` (NGINX devant `CC_RUN_COMMAND` en mode pip) |
| `S3_ENDPOINT_URL`, `S3_REGION`, `S3_BUCKET` | Correspondant au cellar `cetolog-s3-dev` et au bucket `mlflow` |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | Correspondant au cellar `cetolog-s3-dev` |

Dépendances : groupe uv `mlflow-tracking` dans `pyproject.toml` (pas le
groupe `ml`, qui tire aussi torch). Clever installe encore
[`requirements.txt`](../../ml/tracking/requirements.txt) en mode pip ;
le régénérer après un changement de lock / du groupe :

```bash
bash ml/tracking/export_requirements.sh
```

### Enregistrer et promouvoir

Avec `MLFLOW_TRACKING_URI` dans `.env`:

```bash
uv run --group ml python -m ml.register_cetaceanet
```

Permet d'enregistrer une nouvelle version de `embedder` uniquement. Pour la pointer en `@production` (ce que lit `cetolog-ml`):

```bash
uv run --group ml python -m ml.register_cetaceanet --promote
```

Le serve lit toujours :

```text
MODEL_URI=models:/embedder@production
```

Un restart de `cetolog-ml` recharge l’alias (pas besoin de changer
`MODEL_URI` ni de redéployer l’image pour une simple promotion).

## `cetolog-ml`

Application Docker toujours allumée, qui sert le modèle enregistré via
`mlflow models serve`. Image : [`ml/Dockerfile`](../../ml/Dockerfile),
construite depuis la racine du dépôt. `build-ml` et `deploy-ml`
([CI](../../.github/workflows/ci.yaml)) ne reconstruisent cette image
que lorsque `ml/Dockerfile`, `uv.lock` ou `pyproject.toml` change.

### Dimensionnement

| Ressource | Ordre de grandeur |
|---|---|
| RAM | **~8 Go** (PyTorch CPU + CetaceaNet + TTA) |
| vCPU | **2–4** (mesuré : pic ~3,2 / 6 sur L) |
| Instances | 1×**L** pour l’instant (scaler plus tard si besoin) |

Justificatif et mesures live : [sizing.md](sizing.md).

### Setup sur la console

1. Créer l’app Docker `cetolog-ml`.
2. Choisir la taille `L` et laisser l’app **always on**.

Les variables d'environnement suivantes doivent être ajoutées à `cetolog-ml`:


| Variable | Valeur |
|---|---|
| `CC_DOCKERFILE` | `ml/Dockerfile` |
| `MODEL_URI` | `models:/embedder@production` |
| `MLFLOW_TRACKING_URI` | URL HTTPS de `cetolog-mlflow-tracking` |

### Endpoints

| Méthode | Chemin | Rôle |
|---|---|---|
| `GET` | `/ping` | Santé (modèle chargé) → HTTP 200 |
| `POST` | `/invocations` | Embedding d’images |

Contrat `POST /invocations` (`dataframe_records`, voir
[`ml/pyfunc.py`](../../ml/pyfunc.py)) :

```json
{"dataframe_records": [{"image": "<base64 JPEG ou PNG>"}]}
```

Réponse : tenseur float32 de forme `(n, 688)`, lignes normalisées L2
(≈ 1.0). Les chemins de fichiers ne font pas partie du contrat HTTP ;
envoyer des images en base64.

### Smoke HTTP live (après premier deploy)

Une fois l’URL publique connue:

```bash
export CETOLOG_ML_URL="https://app-5ccd58b9-d13c-4ce7-9035-2dcb120ccd7b.cleverapps.io"

# 1) Ping → HTTP 200 (modèle chargé)
curl -fsS "$CETOLOG_ML_URL/ping"

# 2) Invocations (photo réelle locale, hors dépôt)
PHOTO=data/curated/best_of/photos/2026-11-06_bestof_20230307_sete/IND1/D_1_20230307_Sete_CTardy_IMG_4483.jpg
B64=$(base64 < "$PHOTO" | tr -d '\n')
curl -fsS -H "Content-Type: application/json" \
  -d "{\"dataframe_records\":[{\"image\":\"$B64\"}]}" \
  "$CETOLOG_ML_URL/invocations"
```

Attendu : embedding de longueur **688**, L2 ≈ **1.0**, cosine ≈ **1.0**
avec la ligne correspondante de `derived/embeddings/.../cetaceanet.npy`.

Script dédié (recommandé ; utilise `data/` s’il est présent) :

```bash
# Smoke minimal (1 image) + parity npy
CETOLOG_ML_URL="https://app-5ccd58b9-d13c-4ce7-9035-2dcb120ccd7b.cleverapps.io" \
  uv run --group ml python -m ml.stress_live --total 1 --batch-size 1 --order index

# Stress (100 images, chunks sous le timeout gateway ~60s)
uv run --group ml python -m ml.stress_live --total 100 --batch-size 20
```

Live vérifié : ping + invocations (`best_of`) + parity `npy`.
