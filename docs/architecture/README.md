# Architecture decisions (target design)

Design choices for automating Cétolog: intake under the Outline data
contracts, Postgres as system of record, and Miraceti decisions in the
app.

These docs describe the **target** system. They do not all match the
code or bucket layout yet.

| Doc | Topic |
|---|---|
| [pipeline.md](pipeline.md) | End-to-end flow and storage roles |
| [validation.md](validation.md) | Upload gate, staging / accepted / rejected |
| [orchestration.md](orchestration.md) | Queue, workers, job chaining |
| [database.md](database.md) | Tables, provenance vs catalogue role |
| [matching.md](matching.md) | Propositions, decisions, catalogue updates |
| [models.md](models.md) | Default embedder and batch inference |

## Non-goals for day one

- Airflow / Prefect (optional later; jobs stay orchestrator-agnostic)
- Soft `anomalies` on accepted contract data
- Treating S3 `derived/` as source of truth for vectors
- Online HTTP embedding for every pipeline photo
