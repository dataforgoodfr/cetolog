"""Ce que pytest prépare pour les tests.

Les tests qui demandent `catalogue` ou `client` utilisent un vrai Postgres. Ils sont
sautés sans `TEST_DATABASE_URL`. Avec celui de `backend/database/compose.yaml` :

    TEST_DATABASE_URL=postgresql://cetolog:cetolog@localhost:5433/cetolog \
        uv run --group api pytest

Tout se passe dans une base à part, créée puis supprimée : la tienne n'est pas touchée.
"""

import os

import pytest

try:
    from backend.config import Settings
except ImportError:  # sans le groupe `api`
    pass
else:
    # Les réglages de la machine ne doivent pas changer le résultat des tests
    for name, field in Settings.model_fields.items():
        os.environ.pop(field.alias or name.upper(), None)

TEST_DATABASE = "cetolog_test_catalogue"


@pytest.fixture
def catalogue():
    """Un catalogue vide."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        pytest.skip("TEST_DATABASE_URL absente")
    from sqlalchemy import create_engine, make_url, text

    from backend.api.services.catalogue import Catalogue
    from backend.database.models import Base

    admin = create_engine(url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(
            text(f"DROP DATABASE IF EXISTS {TEST_DATABASE} WITH (FORCE)")
        )
        connection.execute(text(f"CREATE DATABASE {TEST_DATABASE}"))
    engine = create_engine(make_url(url).set(database=TEST_DATABASE))
    with engine.begin() as connection:
        connection.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(engine)
    yield Catalogue(engine, "test/v0")
    engine.dispose()
    with admin.connect() as connection:
        connection.execute(text(f"DROP DATABASE {TEST_DATABASE} WITH (FORCE)"))
    admin.dispose()


@pytest.fixture
def client(catalogue, tmp_path, monkeypatch):
    """L'API avec un faux modèle et une vraie base, où 12 dauphins sont connus."""
    from helpers import FakeModel, running_api, vector

    from backend.api.services.matches import Matches
    from backend.api.services.sessions import Sessions
    from backend.api.storage import LocalFolder, Storage

    # TUTR0001 est le plus proche d'une photo rouge, TUTR0012 le plus loin
    for i in range(1, 13):
        catalogue.add(f"TUTR{i:04d}", "D", f"{i}.jpg", f"s{i}", vector(1.0, i / 5))
    monkeypatch.setenv("API_SANS_CLE", "1")
    with running_api(
        model=FakeModel(),
        catalogue=catalogue,
        sessions=Sessions(catalogue.engine, catalogue.model),
        matches=Matches(catalogue.engine, catalogue, "v1.0"),
        storage=Storage(LocalFolder(tmp_path), None),
    ) as client:
        yield client
