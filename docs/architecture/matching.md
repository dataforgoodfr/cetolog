# Matching, propositions, and decisions

## Decision

- **ML proposes, Miraceti decides.**
- Dashboard top-k: compute **on the fly** with SQL + pgvector.
- Persist a **decision** when Miraceti labels; optionally snapshot what
  they saw.
- Updating the catalogue means writing **`individuals` and/or `photos`**
  (then embeddings).

## Propositions: table vs on-the-fly

| Approach | When |
|---|---|
| **On-the-fly SQL** (default for UI) | Interactive matching; rankings follow latest catalogue/embeddings |
| **Materialized `propositions` table** | Optional cache, CSV export, or legacy Gradio |
| **Snapshot on decision** | Audit: what was shown when they chose |

At current catalogue size (~2–3k photos), on-the-fly k-NN style SQL is
acceptable. Prefer that over keeping a always-fresh propositions table.

On decision save, store at least: chosen candidate / “new” / “doubt”,
score if any, and optionally the top-k list shown.

## Decisions (target)

```text
decisions(
  best_of,       -- livraison
  individu,      -- provisional id in that best_of
  decision,      -- recapture | nouveau | doute
  candidat,      -- TUTR… if recapture/nouveau; null if doute
  decide_le,
  …audit fields…
)
primary key (best_of, individu)
```

| UI choice | DB effect |
|---|---|
| Existing `TUTR…` | `recapture` + that code |
| New individual | `nouveau` + allocate new `TUTR…` |
| Doubt | `doute`, no catalogue change |

`propositions` (if stored) remain ML suggestions; **`decisions` is ground
truth**.

## What “update the catalogue” means

### Recapture (existing individual)

- Usually **no** new `individuals` row
- Optionally **insert/replace** catalogue reference `photos` for that
  `individual_id` (best D/G from the session)
- Re-embed if reference photos change

### New individual

1. `INSERT` `individuals` (new `code`)
2. `INSERT` `photos` as catalogue references, `delivery` = best_of
   livraison (see [database.md](database.md))
3. Embed those photos so future matching can find them

### Doubt

No catalogue write.

## Pipeline vs app writes

```text
Worker:   accepted → photos + embeddings
App:      read top-k (SQL) → POST decision → individuals/photos update
```

Catalogue updates from matching are **app (or follow-up job) writes**,
not part of raw validation.
