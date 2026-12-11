# MCD — Base de données matching photo (POC) v.0

> **Statut : base de travail (POC) — à compléter/valider avec la team ML (Machine Learning).**  
> Ce modèle couvre l’authentification (Better Auth), l’upload d’images et le suivi des sessions de matching. Les besoins ML (résultats de matching par image/paire, scores, modèles/versions, feedback d’identification, etc.) seront ajoutés en concertation avec la team ML.

## 1. Objectif

- Permettre à un·e utilisateur·ice authentifié·e de créer une **session de matching** et d’y uploader plusieurs **images** (photos d’individus).
- Lister les sessions avec : date de création, zone géographique, nombre d’individus (photos), statut.
- Rechercher par (optionnel en V.0) : date, zone, nom de l’observateur·ice.
- Permettre aux scripts ML (hors périmètre POC) de mettre à jour le statut de la session.

## 2. Périmètre de modélisation

- **Inclus** : acteur/utilisateur, zone géographique, session de matching, image (individu).
- **Géré par Better Auth (hors MCD métier, mais référencé)** : tables techniques `user`, `session`, `account`, `verification`. L’entité `UTILISATEUR` ci-dessous représente le `user` Better Auth, étendu avec un profil (`role`).
- **À définir avec la team ML** : structure des résultats (scores, paires, identités candidates), version du modèle, traces d’exécution, statuts par image, etc.

## 3. MCD (vue conceptuelle)

```mermaid
erDiagram
    UTILISATEUR ||--o{ SESSION_MATCHING : "cree"
    ZONE_GEOGRAPHIQUE ||--o{ SESSION_MATCHING : "localise"
    SESSION_MATCHING ||--o{ IMAGE : "contient"
    UTILISATEUR o|--o{ IMAGE : "uploade (optionnel)"

    UTILISATEUR {
        text id PK
        string nom
        string email
        enum role_profil
        datetime date_creation
    }

    ZONE_GEOGRAPHIQUE {
        uuid id PK
        string nom UK
    }

    SESSION_MATCHING {
        uuid id PK
        datetime date_creation
        enum statut
        datetime date_mise_a_jour
    }

    IMAGE {
        uuid id PK
        string cle_stockage UK
        string nom_fichier_original
        string type_mime
        int taille_octets
        datetime date_upload
    }
```

> Lecture des cardinalités (Merise) :
> - `UTILISATEUR (0,n) — crée — (1,1) SESSION_MATCHING` : un utilisateur peut créer 0 à N sessions ; une session est créée par exactement 1 utilisateur.
> - `ZONE_GEOGRAPHIQUE (0,n) — localise — (1,1) SESSION_MATCHING` : une zone peut localiser 0 à N sessions ; une session est localisée par exactement 1 zone.
> - `SESSION_MATCHING (0,n) — contient — (1,1) IMAGE` : une session contient 0 à N images ; une image appartient à exactement 1 session.
> - `UTILISATEUR (0,n) — uploade — (0,1) IMAGE` : un utilisateur peut uploader 0 à N images ; une image peut être rattachée à 0 ou 1 utilisateur uploadeur (traçabilité optionnelle, déductible de la session).

## 4. Dictionnaire des entités

| Entité | Description | Attributs clés |
|---|---|---|
| `UTILISATEUR` | Compte applicatif (Better Auth). Représente l’observateur·ice, chercheur·euse, data-analyste ou admin. | `id`, `nom` (recherche), `email` (unique), `role_profil`, `date_creation` |
| `ZONE_GEOGRAPHIQUE` | Référentiel des zones d’observation. | `id`, `nom` (unique) |
| `SESSION_MATCHING` | Lot d’images uploadées pour un traitement de matching. Objet principal de la liste. | `id`, `date_creation`, `statut`, `date_mise_a_jour` |
| `IMAGE` | Photo uploadée (« individu » dans le métier). Le binaire est stocké hors BDD (stockage objet/disque) ; la base conserve les métadonnées. | `id`, `cle_stockage` (unique), `nom_fichier_original`, `type_mime`, `taille_octets`, `date_upload` |

## 5. Règles de gestion

- **RG1 — Authentification** : l’accès est réservé aux utilisateurs authentifiés (Better Auth).
- **RG2 — Profils** : chaque utilisateur possède un profil. POC : tous les profils ont les mêmes droits. Profils prévus : `researcher` (chercheur·euse, identifie les individus), `observer` (observateur·ice, prend/upload les photos), `data_analyst` (contrôle le modèle), `admin` (tous droits). Le profil n’est pas modifiable par l’utilisateur (`input: false`).
- **RG3 — Création de session** : une session est créée par un utilisateur et rattachée à une zone géographique.
- **RG4 — Upload** : une session contient 1 à N images. La création de la session et l’enregistrement des métadonnées images se font dans une même transaction.
- **RG5 — Individu** : le “nombre d’individus” affiché correspond au nombre d’images rattachées à la session.
- **RG6 — Statut** : le statut de session est piloté par le cycle applicatif/ML. Valeurs :

| Statut (DB, EN) | Signification | Libellé UI (FR) |
|---|---|---|
| `pending` | Upload terminé, en attente de prise en charge ML | En attente |
| `processing` | Traitement ML en cours | En cours |
| `matched` | Matching terminé, correspondance trouvée | Matché |
| `partially_matched` | Matching terminé, correspondance partielle | Partiellement matché |
| `unmatched` | Matching terminé, aucune correspondance | Non matché |

- **RG7 — Recherche/liste** : la liste affiche date de création, zone, nombre d’individus, statut. Recherche par date, zone, nom de l’observateur·ice.
- **RG8 — Traçabilité** : `date_creation` / `date_mise_a_jour` conservées. La suppression d’une session supprime ses images (métadonnées) ; la suppression d’un utilisateur/zone référencés est bloquée (historique).

## 6. Hypothèses et points à compléter avec la team ML

Cette section est volontairement ouverte : c’est la base d’échange avec la team ML.

- **Granularité des résultats** : le POC porte le statut au niveau *session*. Faut-il un statut/résultat par image ou par paire d’images ?
- **Entité résultat** : prévoir une entité `RESULTAT_MATCHING` (ex. image source, image candidate, score, décision, rang) ?
- **Identité métier “individu”** : une image représente un individu observé ; faut-il une entité `INDIVIDU` (animal identifié) distincte de la photo ?
- **Versioning modèle** : faut-il tracer le modèle/algorithme/version ayant produit le résultat ?
- **Métadonnées ML utiles** : qualité image, bbox/embedding, date/heure de prise de vue, GPS, confiance, erreurs de traitement.
- **Cycle de statuts** : confirmer les transitions autorisées (`pending` → `processing` → `matched|partially_matched|unmatched`, réessais, échecs).
- **Volumes/performance** : nombre d’images par session, taille max, rétention, archivage.
- **Droits futurs** : aujourd’hui identiques ; définir plus tard la matrice de permissions par profil (qui peut valider un match, relancer un traitement, etc.).

## 7. Correspondance conceptuelle → implantation (indication)

| Concept | Implémentation PostgreSQL prévue |
|---|---|
| `UTILISATEUR` | Table Better Auth `user` (+ champ `role` via `additionalFields`) |
| `ZONE_GEOGRAPHIQUE` | Table `geo_zone` |
| `SESSION_MATCHING` | Table `matching_session` (FK `observer_user_id` → `user.id`, FK `geo_zone_id`) |
| `IMAGE` | Table `matching_image` (FK `matching_session_id`, `storage_key` vers stockage objet) |
| Statuts / rôles | Enums PostgreSQL `matching_session_status`, `user_role` |
| Nombre d’individus | Calculé : `COUNT(image.id)` par session |

## 8. Flow des pages (base de travail, à compléter)

```mermaid
flowchart TB
    A["Connexion (login)"] --> B["Page des sessions\n• Liste des sessions\n• Bouton « Nouvelle session »"]

    S["Optionnel (pas en v.0)\nRecherche / filtrage des sessions"]
    B -.-> S
    S -.-> B

    %% Flow 1 : création
    B -->|"Flow 1 : créer"| C["Création de session\nUpload des photos (individus)"]
    C -->|"Fin de l’upload"| W["Appel webhook\n→ déclenche les scripts Machine Learning"]
    W -->|"Terminé"| D["Retour page des sessions\n+ toaster de confirmation"]
    D --> B

    %% Flow 2 : consultation / matching
    B -->|"Flow 2 : ouvrir une session"| E["Page session (visualisation)\nDétails session + liste des individus"]
    E -->|"Ouvrir un individu"| F["Page matching individu\n• 1 individu sélectionné\n• Photo nageoire dorsale gauche / droite\n• Top 10 résultats ML\n  (candidat, score de confiance, etc.)"]
    F --> G{"Validation du matching\npar l'utilisateur ?"}
    G -->|"Valider / Rejeter"| H["Enregistrer la décision"]
    H --> I{"Individu suivant ?"}
    I -->|"Oui"| F
    I -->|"Non / retour / Fermeture"| E
```

**Notes :**
- **Flow 1** : à la fin de l’upload, un webhook est appelé pour lancer les scripts de Machine Learning ; puis retour à la liste avec toaster de confirmation.
- **Flow 2** : validation/rejet du matching par l’utilisateur, puis passage à l’individu suivant ou **non / retour / fermeture** vers la page session.
- **Optionnel (pas en v.0)** : recherche / filtrage des sessions sur la page liste des sessions.