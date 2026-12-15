# Cétolog

**Automatiser la reconnaissance des grands dauphins, et valoriser les données d'observation de cétacés.**

Projet Data For Good (saison 15), porté par l'association **Miraceti**, qui étudie les cétacés en Méditerranée. Miraceti reconnaît chaque grand dauphin à sa **nageoire dorsale** : les encoches et les cicatrices sont comme une empreinte digitale.

## Les deux objectifs

| | 1. L'outil de matching | 2. La carte interactive |
|---|---|---|
| **Aujourd'hui** | Miraceti compare à la main les photos d'une sortie au catalogue : **45 à 90 minutes par individu** | Cartes et données partagées à la main, une par une |
| **Ce qu'on construit** | Comparer les photos au catalogue par computer vision, puis valider dans une interface | Un portail qui affiche les observations, avec filtres et export |
| **Pour qui** | Outil interne à Miraceti | Outil public |

**Le principe : le ML propose, Miraceti décide.** Le parcours produit est sur [le Figma](https://www.figma.com/board/4hqR7D4iy9CtDQxTRvLoYH/DFG-C%C3%A9tolog-ExMap-Matching-27.10.2026).

## Les données

Pour les récupérer (accès, contenu du bucket, téléchargement) : [notebooks/data_livraison.ipynb](notebooks/data_livraison.ipynb). Le catalogue de la prod est dans la base PostgreSQL : [backend/](backend/README.md).

## Le dépôt

| Dossier | Rôle | Doc |
|---|---|---|
| `dorsalmatch/` | Tout le ML : détourage, empreintes, recherche, top 10, explications, calculs en lot | [README](dorsalmatch/README.md), [le ML](docs/cetolog_ml/README.md) |
| `review/` | L'inspection des erreurs du ML dans FiftyOne | [README](review/README.md) |
| `backend/` | La base PostgreSQL (Clever Cloud), ses migrations Alembic, et l'accès au bucket (`storage.py`) | [README](backend/README.md) |
| `frontend/` | L'application web Next.js (POC / base front-end) | [README](frontend/README.md) |
| `app_carto/` | Le portail cartographique des observations | |
| `notebooks/` | Les explorations : livraison des données, baseline ML, détourage, analyse spatiale | |
| `tests/` | Les tests, sans données ni bucket | |
| `data/` | La copie locale du bucket, jamais dans Git | |

## L'application web (`frontend/`)

Le dossier `frontend/` contient l'application **Next.js** (TypeScript, App Router) du projet. Elle sert de base au front-end et aux POC (notamment l'exploration de faisabilité **Next.js + ONNX** côté navigateur).

Il faut [Node.js](https://nodejs.org/) et `npm`. Depuis la racine du dépôt :

```bash
cd frontend
npm install
```

Commandes utiles (à lancer depuis `frontend/`) :

```bash
npm run dev    # Lance le serveur de développement (http://localhost:3000)
npm run build  # Génère le build de production
npm run start  # Lance le serveur de production (après build)
npm run lint   # Vérifie le code avec ESLint
```

## Installer et tester

Il faut [uv](https://docs.astral.sh/uv/) :

```bash
uv sync --all-groups
```

```bash
uv run pytest -q
```

```bash
uvx pre-commit install
```

## Les règles

> **NE JAMAIS supprimer `raw/` dans le bucket.** Ce sont les zips tels que livrés par Miraceti : la seule couche irremplaçable.

- **Jamais** de `.env`, de clés ou de données dans Git : le dépôt est public.
- **Pas de photos de Miraceti publiées** sans leur accord, ni de noms de personnes (observateurs, photographes).
- **Un code simple**, commenté en français, un fichier par rôle.
