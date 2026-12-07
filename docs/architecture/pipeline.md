# Pipeline and storage

## Decision

Automate:

```text
upload → validate → curate → embed → (best_of) match UI
```

Postgres is the system of record for photo metadata and embeddings.
Object storage keeps immutable raw bytes and optional exports.

## End-to-end flow

```text
Miraceti upload (catalogue or best_of)
      ↓
raw/staging/<livraison>/
      ↓
Hard validation (Outline data contracts)
      ├─ FAIL → raw/rejected/<livraison>__<timestamp>/
      │         + validation report
      │         + livraisons.statut = rejete
      │
      └─ OK  → raw/accepted/<jeu>/<livraison>/
                ↓
              Curate
                ├─ photo files available to the app / ML
                └─ upsert Postgres photos (+ individuals for catalogue)
                ↓
              Embed (default model)
                └─ upsert Postgres embeddings (pgvector)
                ↓
              Dashboard: top-k on the fly (SQL)
                ↓
              Miraceti decision → decisions (+ optional catalogue update)
```

## Storage roles

| Location | Role |
|---|---|
| `raw/staging` | Incoming batch under validation |
| `raw/accepted` | Immutable iso-source (contract OK only) |
| `raw/rejected` | Failed batches + `_validation.json` (audit) |
| Postgres | Photos, individuals, embeddings, livraison status, decisions |
| Photo files for serving | From accepted paths and/or a thin curated layout |
| `derived/` on S3 | Optional export for legacy tools — **not** source of truth |

## Jeux

| Jeu | Meaning |
|---|---|
| `catalogue` | Known dolphins (`TUTR…`), search base |
| `best_of` | One matching session / outing, provisional individuals |

Intake naming follows the Outline data contracts (flat folders, one best
photo per side per individual).

## Curate

Curate means:

1. Read an **accepted** livraison
2. Parse filenames per contract
3. Compute `sha256`
4. Upsert structured rows into Postgres (`photos`, and `individuals` for catalogue)

A CSV “manifest” is optional for humans/debug. The real manifest is the
`photos` table.

Copying bytes into a separate `curated/` tree is optional. Prefer not
duplicating storage if the app can read `raw/accepted/` (or a stable
key convention derived from livraison + filename).

## Idempotency

Every step is safe to retry:

- validate: same livraison → same accept/reject outcome
- curate: upsert by natural keys
- embed: skip existing `(photo_id, model)` vectors
