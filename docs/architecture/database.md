# Database model

## Decision

Postgres (Clever add-on, pgvector available) is the system of record for:

- catalogue individuals and photos (already started for the webapp)
- best_of photos after curate
- embeddings
- livraison processing status
- Miraceti decisions

S3 holds files; it does not own vector search state.

## Current tables (catalogue screen)

Already in `backend/models.py`:

| Table | Row means |
|---|---|
| `individuals` | Known dolphin (`code` = `TUTR0025`, unique) |
| `photos` | Delivered photo file linked to an individual |

`photos` columns follow the catalogue extraction contract (English names):
`delivery`, `original_filename`, `individual_id`, `side`, `date`, `site`,
`sha256`.

## Target additions

| Table | Role |
|---|---|
| `livraisons` | Processing state per delivery (`staging`…`embedde`/`rejete`) |
| `embeddings` (or `empreintes`) | `(photo_id, model)` → pgvector |
| `decisions` | Miraceti label for a best_of provisional individual |

Best_of photos also land in `photos` (or a dedicated table if we must
keep catalogue-only constraints tight). Provisional individuals need a
stable key within a livraison (`1`, `2`, … per contract).

## Split concepts: provenance vs catalogue role

Do **not** overload `delivery` to mean both “file origin” and “this is
catalogue data”.

| Concept | Meaning | Example |
|---|---|---|
| Catalogue membership | Dolphin is known | row in `individuals` |
| Provenance | Which upload produced the file | `source_delivery` / `delivery` |
| Photo role | How we use the file | `catalogue_reference` vs `best_of_query` |

Target shape:

```text
individuals
photos
  delivery (or source_delivery)  ← origin livraison
  role                           ← catalogue_reference | best_of_query | …
  individual_id                  ← set when known / after decision
```

Until `role` exists: convention is “promoted photos keep the best_of
livraison as `delivery`”; membership is still `individuals` + reference
photos.

## Delivery name for app-promoted photos

Newly tagged individuals do **not** need a fake `catalogue_<date>_…`
zip name.

| Origin | `delivery` value |
|---|---|
| Miraceti catalogue export | `catalogue_20261029_miraceti` |
| Validated from matching | the best_of livraison id, e.g. `best_of_20231206_1_PortoVecchio` |
| Optional explicit tag | `promote_<best_of_livraison>` |

## Livraisons status (sketch)

```text
livraisons(
  jeu,
  livraison,
  statut,          -- staging | accepte | curated | embedde | rejete | erreur
  erreurs jsonb,   -- validation report when rejected
  staging_uri,
  accepted_uri,
  rejected_uri,
  maj_le
)
primary key (jeu, livraison)  -- plus attempt id if re-uploads are versions
```
