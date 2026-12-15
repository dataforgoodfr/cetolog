# Logique de matching avec le ML

Ce document temporaire détaille la logique ML pour compléter https://github.com/dataforgoodfr/cetolog/blob/32cd99ab9eab0cff08a8c3d819084d201037d3b7/docs/frontend_v0/arch_mcd.md. A merge ensemble une fois que c'est discuté.

## Tables

L'idée est d'abord de renommer `individuals` et `photos` au singulier pour être cohérent avec le [design du Frontend](https://github.com/dataforgoodfr/cetolog/blob/docs/frontend-v0-matching-mcd/docs/frontend_v0/arch_mcd.md) et Better Auth
(`user`, `session`). Par rapport à ce [commit](https://github.com/dataforgoodfr/cetolog/blob/32cd99ab9eab0cff08a8c3d819084d201037d3b7/docs/frontend_v0/arch_mcd.md), ce qui est proposé ici:

- `photo_session` → lignes de `photo` avec `role = session`
- `RESULTAT_MATCHING` → deux tables séparées `match_candidate` et `matching_decision`

Les tables intervenant dans la logique ML:

- **`individual`** (renommage de `individuals`) : catalogue seulement.
  `code` unique (e.g. `TUTR0025`). Ne pas insérer les dauphins provisoires dans `individual` tant
qu'un humain ne les a pas marqués comme nouveaux. Les dauphins provisoires sont dans `session_individual` (cf. plus bas)
- **`individual_code`** : une seule ligne, `last_number`. Incrémentée dans
  la même transaction qu'une décision `new` (nouvel individu) pour émettre le `TUTR`
  suivant. Démarre au plus haut code déjà présent dans le catalogue.
- **`photo`** (renommage de `photos`) : une table pour les photos du
  catalogue *et* celles de la session. Ajouter `role` (`catalogue` |
  `session`), `session_individual_id` nullable, et `storage_key`. Les
  lignes catalogue gardent `individual_id`. Les lignes de session laissent
  `individual_id` vide jusqu'à ce qu'une décision les promeuve. Unicité
  `(session_individual_id, side)` avec `side` dans `D` | `G`. Une photo de
  session et une photo catalogue sont le même fichier à deux moments de sa
  vie : une seule ligne conserve cette identité.
  - La promotion met à jour `role` et `individual_id` sur la même ligne.
    L'empreinte reste sur ce `photo_id`. La session suivante peut s'en
    servir sans copier le fichier ni le vecteur.
  - Les vecteurs de session et ceux du catalogue partagent une table
    `embedding` et un index pgvector. Le top-k est une jointure filtrée
    sur `role`. Cette jointure n'est pas plus rapide qu'un `UNION ALL` de
    deux tables d'empreintes : à cette taille de catalogue, les deux plans
    sont peu coûteux. Une table réservée au catalogue peut même rendre
    l'index des plus proches voisins plus petit. Une seule table compte
    parce que la promotion ne déplace pas le vecteur.
  - Coût : `individual_id` devient nullable, et les requêtes catalogue
    filtrent sur `role = catalogue`.
- **`matching_session`** : un best-of. `delivery_name` unique
  (`best_of_<AAAAMMJJ>_<N>_<Site>`), date d'observation, numéro de sortie,
  site, `created_by` (identifiant utilisateur Better Auth, texte, pas de
  clé étrangère pour l'instant), statut `pending` | `processing` | `ready`
  | `error`. On sépare ici le statut de l'inférence avec la progression du matching (`matched` / `partially_matched` / `unmatched` comme indiqué [ici](https://github.com/dataforgoodfr/cetolog/blob/32cd99ab9eab0cff08a8c3d819084d201037d3b7/docs/frontend_v0/arch_mcd.md)). L'avancement humain peut être plutôt déduit à partir de:
  `count(decisions) / count(session_individual)`.
- **`session_individual`** : dauphin local de cette sortie
  (`local_number`), unique dans la session, différent de `TUTR*`.
- **`embedder_model`** : `name` et `version` sont le nom et la version du
  modèle enregistré dans MLflow (`embedder` et `3` → `models:/embedder/3`).
  Unicité `(name, version)`. `dim` est la métadonnée journalisée
  `embedding_dim` (688 aujourd'hui) (cf. https://github.com/dataforgoodfr/cetolog/pull/111)
- **`embedding`** : clé primaire `(photo_id, model_id)`, `vector(688)`
  pgvector, norme 1. Upsert idempotent. Remplace
  `derived/embeddings/<livraison>/cetaceanet.npy` comme source de vérité. Une colonne
  typée `vector(n)` ne contient qu'une longueur. `embedder_model.dim`
  l'enregistre et ne rend pas la colonne de largeur variable. En V0, 688.
  Une autre longueur plus tard demande une autre colonne ou une autre
  table. Une colonne `vector` sans longueur peut stocker des tailles
  mélangées, mais ces lignes ne peuvent pas partager un index ANN ni être
  comparées avec `<=>`.
- **`matching_run`** : un passage de classement pour une session.
  `model_id`, `k`, statut, timestamps. Un passage ultérieur (`k` plus
  grand, nouvelle version du modèle, ou rafraîchissement) insère un
  nouveau run et laisse inchangée la liste déjà à l'écran. L'interface
  utilise le dernier run réussi. `k` est fixe pour l'instant et pourra être dynamique plus tard.
- **`match_candidate`** : Une ligne par
  `(run, session_individual, rank)`. Colonnes : `candidate_individual_id`,
  `overall_score`, `score_right`, `score_left`, `rank`. Unicité
  `(run_id, session_individual_id, rank)` et
  `(run_id, session_individual_id, candidate_individual_id)`. Aujourd'hui, `score_right` est le maximum entre le score du cosinus (candidat D / session D), (candidat D, session G). `score_left` est le maximum entre le score du cosinus (candidat G / session D), (candidat G, session G). `overall_score` est le maximum des deux.
- **`matching_decision`** : une décision courante par dauphin de session,
  pas par candidat. `decision` vaut `recapture` | `new` | `doubt`.
  `candidate_individual_id` est renseigné pour une recapture, vide pour un
  doute. Pour `new`, la même transaction incrémente `individual_code` et
  insère le `TUTR`. `run_id` enregistre quel top-k était à l'écran.
  `decided_by`, `decided_at`, `updated_at`. La contrainte Postgres `UNIQUE`
  sur `session_individual_id` vit sur cette table : un second insert pour
  le même dauphin est rejeté.

## Inférence sur le serveur unique `cetolog-ml` (cf. https://github.com/dataforgoodfr/cetolog/pull/111)

En V0, CetaceaNet n'est pas chargé dans l'application web. Un worker (ou
le job d'ingestion) envoie les images en base64 à `POST /invocations` sur l'instance `cetolog-ml` et
écrit la matrice `(n, 688)` reçue sur les photos qu'il a envoyées.

Limites pratiques: une instance Clever L, environ 1,1 image/s:

- envoyer des lots d'environ 20 images ;
- l'application de tracking MLflow est indépendante et reste à 1 instance (SQLite). Elle n'est
  pas sur ce chemin : le modèle lui est chargé dans `cetolog-ml`.


## Deux personnes, une session

Si deux personnes travaillent sur une même session, le design permet de ne pas dupliquer le travail:

- **Embedding.** Le statut `pending` → `processing` → `ready` fait
  qu'un second clic ne lance pas un second job. `(photo_id, model_id)` avec
  `ON CONFLICT DO NOTHING` sert quand le job est relancé après qu'un lot
  précédent ait déjà été stocké : le vecteur reste, et aucune seconde ligne
  n'est ajoutée.
- **Classement.** Un rafraîchissement insère un nouveau `matching_run` et
  laisse inchangée la liste déjà à l'écran. L'interface affiche le dernier
  run réussi. Deux rafraîchissements en même temps font deux runs ;
  `finished_at` choisit celui à afficher.
- **Décision.** Une ligne par dauphin de la sortie, garantie par une
  contrainte d'unicité sur `matching_decision.session_individual_id`. Si
  les deux personnes envoient avant qu'une ligne existe, le premier insert
  gagne et le second heurte cette contrainte.
- **Nouveau code catalogue.** Un `TUTR` n'est attribué que lorsqu'une
  décision est enregistrée comme `new`, pas à l'upload. Le code est
  `TUTR` plus le numéro suivant, complété par des zéros (`TUTR0025`). Une
  ligne globale `individual_code` porte `last_number`, initialisé au plus
  haut code déjà dans le catalogue. Dans la même transaction que la
  décision, `UPDATE individual_code SET last_number = last_number + 1
  RETURNING last_number` verrouille cette ligne et insère `individual`.
  La transaction suivante attend et reçoit le numéro d'après. Ne pas
  utiliser `SELECT max(code)` : deux lecteurs peuvent prendre le même
  maximum. Si l'insert de la décision échoue, la transaction annule et le
  compteur revient avec elle. La même ligne sert toutes les sessions.
