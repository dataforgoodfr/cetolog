# Orchestration (queue and workers)

## Decision

Use a **message queue + background worker**, not an in-request pipeline
and not Airflow/Prefect on day one.

- Upload API: write staging, enqueue work, return `202`
- Worker: consume jobs, run steps, enqueue the next step
- Broker: **Redis** (default), e.g. RQ or arq

Jobs remain plain Python functions so Prefect can wrap them later if
needed.

## Components

| Component | Role |
|---|---|
| Upload API | HTTP: upload + status; publishes messages only |
| Queue (Redis) | Mailbox between API and workers |
| Worker process | Long-running process: reserve → run → ack/retry |
| Postgres | `livraisons.statut` and business tables |
| Cellar S3 | staging / accepted / rejected bytes |

A **worker** is concretely an always-on process, e.g.
`python -m cetolog.worker`, deployed as its own Clever Cloud app (or
process). It is not user-facing HTTP.

## Job chain

Preferred start: **one message per step**, scoped to one livraison.

```text
validate → curate → embed → (best_of only: ready for UI)
```

Message payload (IDs only):

```json
{
  "job": "validate",
  "jeu": "best_of",
  "livraison": "best_of_20231206_1_PortoVecchio",
  "attempt_id": "7c2e…"
}
```

Alternative: a single `process_livraison` job that runs all steps.
Simpler mentally; coarser retries. Prefer step jobs if embed must scale
separately.

## Status lifecycle

```text
staging → accepte → curated → embedde
staging → rejete
(any step) → erreur   # poison / exhausted retries
```

The UI polls `GET /livraisons/{id}` for status and validation errors.

## Concurrency (two zips at once)

- API enqueues two independent messages.
- **One worker:** livraisons run one after the other.
- **Several workers:** livraisons can run in parallel.
- Limit **embed concurrency to 1** if the model is heavy (GPU/RAM).
- Same livraison uploaded twice: enforce uniqueness / lock so only one
  attempt proceeds.

## Failure handling

| Case | Behaviour |
|---|---|
| Transient (S3/DB blip) | Retry with backoff; step idempotent |
| Validation hard fail | `rejete`; do not enqueue curate/embed |
| Crash mid-job | Message retried; other livraisons unaffected |
| Poison message | Dead-letter + `statut = erreur` + alert |

## Why not Prefect/Airflow first?

Miraceti cadence is low (occasional livraisons). A Redis queue + one
worker is enough. Prefect is nicer DX than a DIY queue UI, but adds
platform ops. Revisit if scheduling/observability becomes painful.
