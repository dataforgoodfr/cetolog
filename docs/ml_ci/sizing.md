# Dimensionnement `cetolog-ml`

Mesures live du 2026-12-07 sur
https://app-5ccd58b9-d13c-4ce7-9035-2dcb120ccd7b.cleverapps.io
(instance **1×L**, commit `c6ffece`), via SSH +
`uv run --group ml python -m ml.stress_live`.

## Instance actuelle

| Ressource | Valeur L |
|---|---|
| vCPU | 6 |
| RAM | ~8 Go (`MemTotal` ≈ 7,75 GiB) |
| Scalers | 1 |

## Charge mesurée (100 photos `best_of`, 5×20)

| Métrique | Idle | Sous charge (pic) |
|---|---|---|
| Load avg 1 min | ~0 | **~3,2** (~53 % de 6 cœurs) |
| `MemAvailable` | ~5,3 Go | **~5,1–5,3 Go** |
| `MemFree` | ~0,9 Go | ~0,7–0,9 Go |
| Cache fichiers | ~4,3 Go | ~4,3 Go (poids modèle) |
| Débit | — | **~1,1–1,2 img/s** |

Mémoire « active » approximative :
`MemTotal − MemAvailable` ≈ **2,8 Go** (OS + PyTorch + CetaceaNet).

## Timeout gateway Clever (HTTP 504)

La requête est coupée si le backend ne répond pas assez vite. Le chemin est:

```text
client → load balancer Clever (Sōzu) → instance cetolog-ml (mlflow serve)
```

Sōzu coupe la requête si le backend ne répond pas assez vite. On
reçoit alors **HTTP 504** avec le corps `Request processing time exceeded limit`. L’inférence peut continuer un moment sur l’instance, mais le client a déjà perdu la réponse.

**Mesure sur cet app** (`*.cleverapps.io`, 2026-12-07) :

| Appel | Résultat |
|---|---|
| 1×100 images | **504 à ~60,1 s** |
| 1×56 images | 200 en ~42 s |
| 5×20 images | 200, ~90 s au total |

À ~1,1–1,2 img/s, 100 images demandent ~75–90 s d’inférence CPU: on dépasse le plafond observé (~60 s). L’upload / base64 compte peu face à ça.

Le timeout backend est annoncé à **180 s** sur le LB partagé
([troubleshooting](https://www.clever.cloud/developers/doc/find-help/troubleshooting)). En pratique ici on a vu **~60 s** — traiter **60 s** comme la limite opératoire jusqu’à preuve du contraire (région / `cleverapps.io` / réglage Sōzu).

Le plafond pratique d’un seul `POST /invocations` est
ce timeout HTTP (~50–60 images à notre débit), puis la RAM pour
décoder les JPEG.
