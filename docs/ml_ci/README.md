# MLflow sur Clever Cloud

Deux applications Clever distinctes :

| App | Rôle | Runtime |
|---|---|---|
| `cetolog-mlflow-tracking` | Tracking UI, Model Registry, proxy d’artefacts | Python (`ml/tracking/`) |
| `cetolog-ml` | Serve `models:/embedder@production` | Docker (`ml/Dockerfile`) |

Le registre et les artefacts passent par le tracking ; le serve ne lit que
`MLFLOW_TRACKING_URI` et l’alias `@production`.

## `cetolog-mlflow-tracking`

Application Python (pas Docker : un FS Bucket ne se monte pas sur Docker),
même organisation que `cetolog-web`. Entrypoint :
[`ml/tracking/start.sh`](../../ml/tracking/start.sh).

| Concern | Choix |
|---|---|
| Métadonnées (SQLite) | FS Bucket monté en `mlflow-data/` → `mlflow.db` |
| Artefacts | Cellar `s3://cetolog-data/mlflow` via `--serve-artifacts` |
| Instances | **1 seule** (verrous SQLite locaux au processus) |

Redéploiements : la base reste sur le FS Bucket ; les artefacts restent sous
le préfixe Cellar `mlflow/`. Sauvegardes FS Clever (24h/72h) pour cette
étape ; Postgres pourra remplacer SQLite plus tard sans renommer l’app.

### Console / add-ons

1. Créer l’app Python `cetolog-mlflow-tracking`, région = celle du FS Bucket.
2. Créer un FS Bucket, le lier, monter :
   - `CC_FS_BUCKET=/mlflow-data:<BUCKET_HOST>`
   - le dossier `mlflow-data/` ne doit **pas** exister non vide dans le dépôt
     (cible de montage vide ou absente).
3. Fixer l’échelle à **1** instance.
4. Après le premier déploiement : copier l’URL publique
   `https://app-….cleverapps.io` dans le `.env` local comme
   `MLFLOW_TRACKING_URI`.

Variables côté tracking :

| Variable | Valeur |
|---|---|
| `CC_APP_FOLDER` | `ml/tracking` |
| `CC_PYTHON_VERSION` | `3.13` |
| `CC_RUN_COMMAND` | `bash start.sh` (cwd = `CC_APP_FOLDER`, donc `ml/tracking`) |
| `PORT` | `9000` (NGINX devant `CC_RUN_COMMAND` en mode pip) |
| `S3_ENDPOINT_URL`, `S3_REGION`, `S3_BUCKET` | Cellar (`cetolog-data`) |
| `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY` | Cellar |
| `MLFLOW_S3_ENDPOINT_URL` | même valeur que `S3_ENDPOINT_URL` (sinon `start.sh` la dérive) |
| `AWS_REQUEST_CHECKSUM_CALCULATION` | `when_required` (défaut aussi dans `start.sh`) |
| `AWS_RESPONSE_CHECKSUM_VALIDATION` | `when_required` |
| `CC_HTTP_BASIC_AUTH` | `login:password` — **recommandé** ; pas de registre public ouvert |

Les clients (register / serve) n’ont **pas** besoin des secrets Cellar :
le tracking proxifie les artefacts. Seul `MLFLOW_TRACKING_URI` suffit
(plus login/password si basic auth).

Secrets GitHub de la CI : `CLEVER_TOKEN`, `CLEVER_SECRET` et
`CLEVER_APP_ID_MLFLOW_TRACKING` (job `deploy-mlflow-tracking` sur `main`).

### Enregistrer et promouvoir

Avec `MLFLOW_TRACKING_URI` dans `.env` (voir [`.env.example`](../../.env.example)) :

```bash
uv run --group ml python -m ml.register_cetaceanet
```

Nouvelle version de `embedder` uniquement. Pour la pointer en
`@production` (ce que lit `cetolog-ml`) :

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
| vCPU | **2–4** |
| Instances | 1 au départ (scaler plus tard si besoin) |

### Console Clever

1. Créer l’app Docker `cetolog-ml` (organisation MIRACETI).
2. La lier à ce dépôt (même remote que demo / frontend).
3. Appliquer le dimensionnement ci-dessus ; laisser l’app **always on**.
4. Après le premier déploiement : noter l’URL publique
   `https://app-….cleverapps.io` pour les smokes (`CETOLOG_ML_URL`).

Variables à renseigner dans la console :

| Variable | Valeur |
|---|---|
| `CC_DOCKERFILE` | `ml/Dockerfile` |
| `MODEL_URI` | `models:/embedder@production` |
| `MLFLOW_TRACKING_URI` | URL HTTPS de `cetolog-mlflow-tracking` |
| `MLFLOW_TRACKING_USERNAME` / `MLFLOW_TRACKING_PASSWORD` | Si le tracking a `CC_HTTP_BASIC_AUTH` |
| `HF_HOME` | optionnel (défaut image : `/tmp/huggingface`) |
| `CC_HTTP_BASIC_AUTH` | optionnel sur le serve (`login:password`) |
| `PORT` | laissé à Clever (`8080` dans l’image) |

Pas de secrets Cellar sur cette app : le tracking proxifie les artefacts ;
les poids CetaceaNet se chargent depuis Hugging Face au démarrage.

Secrets GitHub de la CI : `CLEVER_TOKEN`, `CLEVER_SECRET` et
`CLEVER_APP_ID_ML` (jobs `build-ml` + `deploy-ml` sur `main`).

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

Une fois l’URL publique connue, vérifier à la main (ajouter `-u user:password`
si `CC_HTTP_BASIC_AUTH` est activé sur `cetolog-ml`) :

```bash
export CETOLOG_ML_URL="https://app-….cleverapps.io"

# 1) Ping → HTTP 200 (modèle chargé)
curl -fsS "$CETOLOG_ML_URL/ping"

# 2) Invocations avec un JPEG synthétique (pas une photo Miraceti)
#    → HTTP 200, vecteur de longueur 688, norme L2 ≈ 1.0
B64=$(base64 < ml/fixtures/smoke.jpg | tr -d '\n')
curl -fsS -H "Content-Type: application/json" \
  -d "{\"dataframe_records\":[{\"image\":\"$B64\"}]}" \
  "$CETOLOG_ML_URL/invocations"
```

Attendu : embedding de longueur **688**, L2 ≈ **1.0**. Optionnel : même
fixture via `Embedder("cetaceanet")` en local ; cosine similarity remote ↔
local ≈ **1.0**.

Script dédié (recommandé) :

```bash
CETOLOG_ML_URL="https://app-….cleverapps.io" \
  uv run --group ml python -m ml.smoke_live
```

Pas de job CI automatique sur l’URL live pour l’instant ; le smoke manuel
suffit après le premier deploy réussi.

## Où on en est

**Fait :** runtime tracking (`ml/tracking/`), register via proxy d’artefacts,
Dockerfile / pyfunc serve (`cetolog-ml`), doc + deploy CI tracking et serve.

**À faire :** smoke HTTP live après le premier deploy de `cetolog-ml`,
domaine custom pour l’URL de tracking.
