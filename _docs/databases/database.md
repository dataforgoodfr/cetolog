# La base de données

*Mis à jour le 31/12/2026*

Un Postgres avec l'extension pgvector. S3 garde les fichiers ; la base garde ce qu'on sait de chaque photo, son empreinte et les choix humains.

## Le schéma

```mermaid
erDiagram
    individuals |o--o{ photos : "est sur"
    sessions |o--o{ photos : "contient"
    photos ||--o{ embeddings : "a pour empreinte"
    sessions ||--o{ matches : "donne"
    individuals |o--o{ matches : "est choisi dans"

    individuals {
        int id PK
        text code UK "TUTR0025"
    }
    photos {
        int id PK
        text storage_key UK "le chemin dans S3"
        bool is_reference "vrai : photo du catalogue"
        int individual_id FK "vide : dauphin pas encore reconnu"
        int session_id FK "vide : pas dans une sortie"
        int local_number "n° du dauphin dans la sortie"
        text side "D ou G"
        date date
        text site
        text delivery "la livraison du catalogue"
        text original_filename
        text sha256 "repère deux fichiers identiques"
    }
    embeddings {
        int id PK
        int photo_id FK
        text model "cetaceanet/v0"
        vector vector "688 nombres"
    }
    sessions {
        int id PK
        text name UK "best_of_20230307_1_Sete"
        date date
        int number "n° de la sortie ce jour-là"
        text site
        text created_by
        timestamptz created_at
    }
    matches {
        int id PK
        int session_id FK
        int local_number "n° du dauphin dans la sortie"
        jsonb candidates "les dauphins proposés"
        text model
        text recipe_version "v1.0"
        text decision "match, new, doubt ; vide : à valider"
        int individual_id FK "le dauphin choisi"
        text decided_by
        timestamptz decided_at
        timestamptz created_at
    }
```

## Les tables

| Table | Une ligne = |
|---|---|
| `individuals` | un dauphin connu |
| `photos` | un fichier dans S3 |
| `embeddings` | l'empreinte d'une photo, calculée par un modèle |
| `sessions` | une sortie en mer |
| `matches` | les propositions du modèle pour un dauphin d'une sortie, et le choix humain |

- **Une empreinte par photo et par modèle** : celles de deux modèles peuvent cohabiter.
- **Relancer le modèle ou corriger un choix ajoute une ligne** dans `matches` : la plus récente compte, l'historique reste.

## De S3 à la base

| Dossier S3 | En base | Chargé par |
|---|---|---|
| `catalogue/` | `photos` avec `is_reference` vrai, `individuals`, `embeddings` | `backend/database/seed.py` |
| `best_of/historique_…`, annotée | `photos` avec `is_reference` faux et `individual_id` rempli, `embeddings` | `backend/database/seed.py` |
| `best_of/` : les 51 sorties annotées | pareil, plus `sessions` et `matches` : le choix de Miraceti est déjà enregistré | `backend/database/seed.py` |
| `best_of/best_of_20230307_1_Sete`, pas annotée | `sessions`, `photos` avec `is_reference` faux et `individual_id` vide, `embeddings` | l'API, photo par photo |

Les photos annotées ne doivent jamais entrer comme références : le modèle retrouverait ses propres photos, et le score serait faux.

## Base locale et base de prod

**Le code monte, les données descendent.** Une base locale ne remonte jamais en prod.

```mermaid
flowchart LR
    claire["Miraceti<br/>ajoute une sortie, valide un dauphin"] --> prod[("Base de prod")]
    dev["Dev<br/>code + migrations"] -->|"PR, puis main"| prod
    prod -->|"chaque jour"| sauvegarde["Sauvegarde<br/>Clever Cloud"]
    prod -->|"GitHub Action<br/>chaque semaine ou à la main"| dump["Dump daté<br/>S3 : pg_dumps/"]
    dump -->|pg_restore| devlocale[("Base locale<br/>d'un dev")]
```

| | Sauvegarde | Dump |
|---|---|---|
| Sert à | ne pas perdre les choix de Miraceti | développer avec de vraies données |
| Fait par | Clever Cloud | une GitHub Action |
| Fréquence | chaque jour, gardée 7 jours | chaque semaine, ou à la main |

Les règles :

- **La prod ne se recharge jamais de zéro** : les choix de Miraceti n'existent que là.
- **Un dump est daté et jamais écrasé** : `cetolog_2027-01-05.dump`. Il va dans `pg_dumps/`, à côté des photos dans [S3](datalake.md).
- **Le dépôt est public** : le dump ne passe jamais par les fichiers de la GitHub Action, et l'adresse de la base reste dans les secrets GitHub, avec un compte en lecture seule.

## Où c'est dans le code

- Les tables : [`backend/database/models.py`](../../backend/database/models.py)
- Les migrations : [`backend/database/migrations/versions/`](../../backend/database/migrations/versions)
- Créer la base en local : [`backend/README.md`](../../backend/README.md)

Les tables ne changent que par une migration, jamais à la main.
