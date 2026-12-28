# MCD — Base de données matching photo (POC) v.0

> **Statut : base de travail (POC) — à compléter/valider avec la team ML (Machine Learning).**  
> Ce modèle couvre l’authentification (Better Auth), l’upload/import d’un best-of et le suivi des sessions de matching. Il doit être aligné avec le **backend existant** (`backend/`, Alembic/SQLAlchemy, source de vérité du schéma) et avec le contrat ML. Les besoins ML (résultats détaillés, versioning modèle, feedback d’identification, etc.) seront affinés en concertation avec la team ML.

## 1. Objectif

- Permettre à un·e utilisateur·ice authentifié·e de créer/importer une **session de matching** (best-of / sortie) et d’y associer plusieurs **photos** d’individus.
- Lister les sessions avec : date d’observation/création, site/zone, nombre d’individus, statut.
- Rechercher par (optionnel en v.0) : date, site/zone, nom de l’observateur·ice.
- Permettre aux scripts ML (hors périmètre POC) de traiter la session et de proposer des candidats de matching ; permettre à l’utilisateur de valider/rejeter un matching.

## 2. Périmètre de modélisation

- **Existant backend (à conserver / aligner)** :
  - `individuals` : référentiel catalogue des individus identifiés (`code` type `TUTR0025`, unique).
  - `photos` : photos du **catalogue** (livraison, fichier d’origine, individu catalogue, côté `D/G`, date, site, `sha256`).
  - Migrations gérées par **Alembic/SQLAlchemy** (`backend/models.py` + `backend/alembic/versions/`) = **source de vérité unique** du schéma.
- **Nouveau périmètre (à modéliser)** : session de matching / best-of, individus de session (n° local), photos de session, résultats ML (top 10) et validation utilisateur.
- **Géré par Better Auth (hors MCD métier, mais référencé)** : tables techniques `user`, `session`, `account`, `verification`. L’entité `UTILISATEUR` ci-dessous représente le `user` Better Auth, étendu avec un profil (`role`).
- **À définir avec la team ML** : structure finale des résultats (scores, paires, rang), version du modèle, traces d’exécution, statuts par individu/image, règles de normalisation.

## 3. MCD (vue conceptuelle)

```mermaid
erDiagram
    UTILISATEUR ||--o{ SESSION_MATCHING : "cree"
    ZONE_GEOGRAPHIQUE ||--o{ SESSION_MATCHING : "localise"
    SESSION_MATCHING ||--o{ INDIVIDU_SESSION : "contient"
    INDIVIDU_SESSION ||--o{ PHOTO_SESSION : "possede"
    INDIVIDU_SESSION ||--o{ RESULTAT_MATCHING : "recoit"
    INDIVIDU_CATALOGUE ||--o{ RESULTAT_MATCHING : "candidat"
    UTILISATEUR o|--o{ RESULTAT_MATCHING : "valide"

    UTILISATEUR {
        text id PK
        string nom
        string email
        enum role_profil
        datetime date_creation
    }

    ZONE_GEOGRAPHIQUE {
        uuid id PK
        string nom UK "site"
    }

    SESSION_MATCHING {
        uuid id PK
        string nom_livraison UK "best_of_<AAAAMMJJ>_<N>_<Site>"
        date date_observation
        int numero_sortie
        enum statut
        datetime date_creation
        datetime date_mise_a_jour
    }

    INDIVIDU_SESSION {
        uuid id PK
        int numero_local "n° individu dans la sortie"
        string heure_observation "optionnel, saisie manuelle"
    }

    PHOTO_SESSION {
        uuid id PK
        string nom_fichier_origine
        enum cote "D/G (canonique)"
        date date_observation
        date date_photo_exif "optionnel"
        string sha256 "empreinte fichier"
        string cle_stockage UK
        string type_mime
        int taille_octets
        datetime date_upload
    }

    INDIVIDU_CATALOGUE {
        int id PK
        string code UK "TUTR0025"
    }

    RESULTAT_MATCHING {
        uuid id PK
        int rang "top 10"
        float score_confiance
        string version_modele "a preciser"
        enum decision_utilisateur "valide/rejete/incertain"
        datetime date_execution
        datetime date_decision
    }
```

> Lecture des cardinalités (simplifiée) :
> - `UTILISATEUR (0,n) — crée — (1,1) SESSION_MATCHING` : une session est créée/importée par 1 utilisateur.
> - `ZONE_GEOGRAPHIQUE (0,n) — localise — (1,1) SESSION_MATCHING` : une session correspond à 1 site/zone.
> - `SESSION_MATCHING (0,n) — contient — (1,1) INDIVIDU_SESSION` : une session (best-of/sortie) contient 0 à N individus locaux.
> - `INDIVIDU_SESSION (0,n) — possède — (1,1) PHOTO_SESSION` : un individu de session possède 1 à N photos (en pratique 1 par côté, gauche/droite, selon le contrat).
> - `INDIVIDU_SESSION (0,n) — reçoit — (1,1) RESULTAT_MATCHING` : un individu de session reçoit 0 à N candidats de matching.
> - `INDIVIDU_CATALOGUE (0,n) — candidat — (1,1) RESULTAT_MATCHING` : un résultat pointe vers 0 ou 1 individu catalogue (`TUTR...`) selon le type de sortie ML.
> - `UTILISATEUR (0,n) — valide — (0,1) RESULTAT_MATCHING` : une décision peut être portée par un utilisateur.

## 4. Dictionnaire des entités

| Entité | Description | Attributs clés |
|---|---|---|
| `UTILISATEUR` | Compte applicatif (Better Auth). Observateur·ice, chercheur·euse, data-analyste ou admin. | `id`, `nom` (recherche), `email` (unique), `role_profil`, `date_creation` |
| `ZONE_GEOGRAPHIQUE` | Référentiel des zones/sites d’observation (`site` dans le contrat ML). | `id`, `nom` (unique) |
| `SESSION_MATCHING` | Best-of / sortie = session de matching. Objet principal de la liste. | `id`, `nom_livraison`, `date_observation`, `numero_sortie`, `statut`, `date_creation`, `date_mise_a_jour` |
| `INDIVIDU_SESSION` | Individu local dans une sortie/best-of (numéro de la sortie, ex. 1, 2…). Distinct de l’individu catalogue. | `id`, `numero_local`, `heure_observation` (à confirmer) |
| `PHOTO_SESSION` | Photo d’un individu de session (dorsale gauche/droite). Le binaire est stocké hors BDD ; la base conserve les métadonnées. | `id`, `nom_fichier_origine`, `cote`, `date_observation`, `date_photo_exif`, `sha256`, `cle_stockage` |
| `INDIVIDU_CATALOGUE` | Individu de référence du catalogue existant (`backend.individuals`, code `TUTR...`). | `id`, `code` |
| `RESULTAT_MATCHING` | Candidat proposé par le ML pour un individu de session, éventuellement validé par un utilisateur. | `id`, `rang`, `score_confiance`, `version_modele`, `decision_utilisateur`, `date_execution`, `date_decision` |

## 5. Règles de gestion

- **RG1 — Authentification** : l’accès est réservé aux utilisateurs authentifiés (Better Auth).
- **RG2 — Profils** : profils prévus : `researcher`, `observer`, `data_analyst`, `admin`. POC : droits identiques. Le profil n’est pas modifiable par l’utilisateur (`input: false`).
- **RG3 — Session = best-of / sortie** : une session de matching correspond à une livraison best-of (`best_of_<AAAAMMJJ>_<N>_<Site>`). Elle est créée/importée par un utilisateur et rattachée à un site/zone.
- **RG4 — Upload / ingestion** : l’utilisateur ne doit pas nommer manuellement les fichiers/dossiers. Le front collecte les métadonnées minimales (site, date d’observation, n° de sortie, etc. à confirmer) puis l’upload/import est structuré. Le backend (job/script, dans l’esprit de `seed_catalog.py`) valide le contrat, normalise les noms, calcule le `sha256` et peuple la BDD. Une livraison déjà conforme au contrat peut être importée directement.
- **RG5 — Individu de session** : un individu de session est identifié par son numéro local dans la sortie. Il possède idéalement 1 photo par côté (`D/G`), la meilleure, conformément au contrat.
- **RG6 — Lien catalogue** : la décision de matching doit permettre de rattacher un individu de session à un individu du catalogue (`TUTR...`) lorsqu’un match est confirmé.
- **RG7 — Statut** : le statut de session est piloté par le cycle applicatif/ML.

| Statut (DB, EN) | Signification | Libellé UI (FR) |
|---|---|---|
| `pending` | Upload/import terminé, en attente de prise en charge ML | En attente |
| `processing` | Traitement ML en cours | En cours |
| `matched` | Matching terminé, correspondance trouvée | Matché |
| `partially_matched` | Matching terminé, correspondance partielle | Partiellement matché |
| `unmatched` | Matching terminé, aucune correspondance | Non matché |

- **RG8 — Recherche/liste** : la liste affiche date (observation/création à confirmer), zone/site, nombre d’individus, statut. Recherche par date, site/zone, nom de l’observateur·ice.
- **RG9 — Traçabilité** : conserver `date_creation` / `date_mise_a_jour`, l’origine de la livraison (`nom_livraison`) et les empreintes (`sha256`) pour détecter les doublons.
- **RG10 — Source de vérité schéma** : le schéma est porté par **Alembic/SQLAlchemy** dans `backend/` (pas de seconde source de vérité).

## 6. Hypothèses et points à compléter avec la team ML

- **Nommage / ingestion** : confirmer le flux cible (formulaire + upload structuré vs import d’une livraison déjà conforme) et le rôle du job backend best-of.
- **Individu de session** : confirmer la modélisation du numéro local de sortie comme entité distincte de `individuals` (catalogue `TUTR...`).
- **Côté photo** : convention canonique en base (`D/G` ou `DD/DG`) et règle de normalisation à l’ingestion.
- **Dates/heures** : source de vérité entre date d’observation (nom fichier), date EXIF, heure d’observation manuelle, date d’upload.
- **Champs obligatoires** : `nom_livraison`, `n_sortie`, `site`, `date_observation`, `heure_observation`, `sha256`, `nom_fichier_origine`.
- **Résultats ML** : structure du top 10 (rang, score, candidat catalogue, seuils), version du modèle/exécution, stockage des scores.
- **Validation utilisateur** : valeurs de décision (validé/rejeté/incertain), niveau de validation (par candidat, par individu de session), auteur et horodatage.
- **Lien catalogue** : cardinalité du lien individu de session ↔ individu catalogue (0/1 ou historique de validations).
- **Tables existantes** : articulation entre `photos` (catalogue existant) et `photo_session` (best-of) — table séparée ou généralisation à valider.
- **Volumes/performance** : nombre d’images par session, taille max, rétention, archivage.

## 7. Correspondance conceptuelle → implantation (indication)

| Concept | Implémentation PostgreSQL prévue |
|---|---|
| `UTILISATEUR` | Table Better Auth `user` (+ champ `role` via `additionalFields`) |
| `ZONE_GEOGRAPHIQUE` | Table `geo_zone` (ou équivalent `site`) |
| `SESSION_MATCHING` | Table `matching_session` / `best_of_delivery` (à nommer avec la team ML) |
| `INDIVIDU_SESSION` | Table dédiée (n° local par session/sortie) |
| `PHOTO_SESSION` | Table dédiée best-of (ou extension contrôlée de la logique `photos`) avec FK session/individu session |
| `INDIVIDU_CATALOGUE` | Table existante `individuals` (`backend/models.py`) |
| `RESULTAT_MATCHING` | Table de résultats/candidats ML + décision utilisateur |
| Statuts / rôles / côté | Enums PostgreSQL (`matching_session_status`, `user_role`, `photo_side`, etc.) |
| Nombre d’individus | Calculé : `COUNT(DISTINCT individu_session.id)` (ou équivalent) par session |
| Source de vérité schéma | Alembic/SQLAlchemy (`backend/`) |

## 8. Flow des pages (base de travail, à compléter)

```mermaid
flowchart TB
    A["Connexion (login)"] --> B["Page des sessions\n• Liste des sessions\n• Bouton « Nouvelle session »"]

    S["Optionnel (pas en v.0)\nRecherche / filtrage des sessions"]
    B -.-> S
    S -.-> B

    %% Flow 1 : création
    B -->|"Flow 1 : créer"| C["Création / import de session (best-of)\n• Saisie métadonnées minimales (site, date, n° sortie...)\n• Upload structuré des photos (G/D) ou import livraison conforme"]
    C -->|"Fin de l’upload/import"| J["Job backend d’ingestion\n(validation contrat, normalisation, sha256, peuplement BDD)"]
    J -->|"Déclenchement"| W["Webhook / appel ML\n→ lance les scripts Machine Learning"]
    W -->|"Terminé"| D["Retour page des sessions\n+ toaster de confirmation"]
    D --> B

    %% Flow 2 : consultation / matching
    B -->|"Flow 2 : ouvrir une session"| E["Page session (visualisation)\nDétails session + liste des individus"]
    E -->|"Ouvrir un individu"| F["Page matching individu\n• 1 individu de session sélectionné\n• Photo nageoire dorsale gauche / droite\n• Top 10 résultats ML\n  (candidat catalogue TUTR..., score de confiance, etc.)"]
    F --> G{"Validation du matching\npar l'utilisateur ?"}
    G -->|"Valider / Rejeter"| H["Enregistrer la décision\n(lien individu session ↔ individu catalogue)"]
    H --> I{"Individu suivant ?"}
    I -->|"Oui"| F
    I -->|"Non / retour / Fermeture"| E
```

**Notes :**
- **Flow 1** : l’utilisateur ne nomme pas manuellement les fichiers. Les métadonnées minimales sont saisies, puis un job backend (contrat de livraison / style `seed_catalog.py`) valide et ingère les données avant le déclenchement ML (webhook).
- **Flow 2** : validation/rejet du matching par l’utilisateur, avec rattachement attendu à un individu du catalogue (`TUTR...`) ; puis passage à l’individu suivant ou **non / retour / fermeture** vers la page session.
- **Optionnel (pas en v.0)** : recherche / filtrage des sessions sur la page liste des sessions.
- **À confirmer avec la team ML/backend** : champs obligatoires du formulaire, format d’import (dossier/zip), convention de côté (`D/G`), et structure de stockage des résultats/validations.
