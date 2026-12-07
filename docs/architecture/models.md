# Default model and embeddings

## Decision

- **First slice (now):** CetaceaNet is registered in MLflow as
  `embedder` and served on Clever app `cetolog-ml`
  (`mlflow models serve`, `MODEL_URI=models:/embedder@production`).
  Callers use `POST /invocations` (base64 images → unit-norm 688-d
  vectors). See [docs/ml_ci](../ml_ci/README.md).
- **Later (pipeline):** embeddings for catalogue / livraison photos are
  produced by a **batch job** in the worker, not by calling the HTTP
  service for every pipeline photo.
- One **default model** is selected from the registry (alias
  `@production`).
- Vectors live in **Postgres + pgvector**, keyed by `(photo_id, model)`.

## Batch vs API serving

| Mode | Use |
|---|---|
| **HTTP on `cetolog-ml`** | Live scoring / future FastAPI calling `/invocations` (current deploy) |
| **Batch embed in worker** | Pipeline after curate (target default for catalogue volume) |

Loading CetaceaNet (or another backbone) once per worker process and
embedding a livraison in batches matches the current `Embedder` design.
The Clever HTTP serve reuses the same `Embedder` behind an MLflow
PyFunc (`ml/pyfunc.py`).

## Registry (MLflow)

MLflow on `cetolog-mlflow-tracking` is used to:

- register embedders (`embedder`, later `miewid`, …)
- mark one version with the **`production`** alias
- record evaluation metrics on historique when comparing models

The serve app resolves:

```text
MODEL_URI=models:/embedder@production
```

The future embed job can resolve the same default:

```text
default_model = registry.get("embedder", alias="production")
```

Do not hard-code only a Hugging Face path forever; HF remains a valid
artifact source behind the registry URI (weights load via
`Embedder("cetaceanet")` at serve / job start).

## Storage

```text
embeddings / empreintes
  photo_id → photos.id
  model      -- name (+ version if needed)
  vector     -- unit-length, pgvector
```

Optional S3 `derived/embeddings/**.npy` export for legacy demos; the
dashboard and matching should read Postgres.

## After catalogue updates

When Miraceti promotes photos into the catalogue:

1. Insert/update `photos`
2. Enqueue embed for those photo ids (same default model)
3. On-the-fly top-k automatically sees new vectors

No need to rebuild a global propositions table if the UI queries live.
