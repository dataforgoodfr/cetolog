# Validation and raw layout

## Decision

Validate **before** promoting into accepted raw. Contract violations are
**hard failures**: reject the livraison (or require a fixed re-upload).
Do not accept invalid rows and tag them with soft `anomalies`.

## Raw layout

```text
raw/
├── staging/<livraison>/                 # upload in progress / under check
├── accepted/<jeu>/<livraison>/          # contract OK, immutable
└── rejected/<livraison>__<timestamp>/   # failed attempt + report
    ├── …files…
    └── _validation.json
```

Rule for downstream jobs: **only `raw/accepted/` is iso-source**.

## Hard errors (reject)

Aligned with the Outline contracts, including:

- unparsable or non-compliant filename / folder name
- not `.jpg`
- layout not flat when the contract requires flat
- folder fields ≠ filename fields (`date`, `N`, `site`, …)
- site not in the shared site list (when enforced)
- duplicate `sha256` in the livraison
- two photos for the same individual + side

These are **not** soft anomalies.

## Soft / business cases (do not block as contract errors)

| Case | Handling |
|---|---|
| Filename date ≠ EXIF date | Keep contract rule for `date`; optional warning |
| Best-of photo already in catalogue (`sha256`) | Business event (already known), not a naming failure |
| Doubt during matching | App decision, after intake |

## Trace of failures

Keep both:

1. **S3** — `raw/rejected/…` + `_validation.json`
2. **Postgres** — `livraisons` row with `statut = rejete` and `erreurs` (JSONB)

Example report:

```json
{
  "livraison": "best_of_20231206_1_PortoVecchio",
  "statut": "rejete",
  "valide_le": "2026-03-01T14:22:33Z",
  "erreurs": [
    {
      "code": "doublon_sha256",
      "fichiers": ["D_1_....jpg", "D_1_....copie.jpg"]
    },
    {
      "code": "deux_photos_meme_cote",
      "individu": "1",
      "cote": "D",
      "fichiers": ["D_1_a.jpg", "D_1_b.jpg"]
    }
  ]
}
```

## Anomalies column

For **new contract intake**: no per-photo `anomalies` on accepted data.
Rejection reasons live on the failed livraison attempt.

Legacy messy exports (current bucket zips) may still need a one-off
migration/quarantine path; that is not the steady-state model.

## Partial batches

Prefer **reject the whole livraison** if any hard error is present.
Simpler than accepting 20/22 files.
