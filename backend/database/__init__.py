"""Tout ce qui concerne la base Postgres.

- `models.py` : les tables ; `migrations/` : leurs changements, avec Alembic ;
- `connection.py` : s'y connecter ;
- `seed.py` : la remplir depuis `data/` ;
- `compose.yaml` : un Postgres local. En prod, c'est l'add-on de Clever Cloud.
"""
