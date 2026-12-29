"""Ce qu'Alembic lance à chaque commande. La base est `DATABASE_URL`."""

import os
from logging.config import fileConfig

from alembic import context
from dotenv import load_dotenv

from backend.database.connection import connect
from backend.database.models import Base

load_dotenv()
fileConfig(context.config.config_file_name)


def include_object(object, name, type_, reflected, compare_to):
    # Ignore les tables de la base absentes des modèles : spatial_ref_sys,
    # installée par PostGIS sur l'add-on Clever, ne doit pas être supprimée.
    return not (type_ == "table" and reflected and compare_to is None)


def migrate(**target) -> None:
    context.configure(
        target_metadata=Base.metadata, include_object=include_object, **target
    )
    with context.begin_transaction():
        context.run_migrations()


if context.is_offline_mode():  # `upgrade head --sql` : affiche le SQL, sans l'exécuter
    migrate(
        dialect_name="postgresql",
        dialect_opts={"paramstyle": "named"},  # sinon les % sortent en double
        literal_binds=True,
    )
else:
    with connect(os.environ["DATABASE_URL"]).connect() as connection:
        migrate(connection=connection)
