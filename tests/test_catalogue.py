"""Le SQL du catalogue, sur un vrai Postgres + pgvector.

Sauté sans `TEST_DATABASE_URL`. En local, la base de `backend/api/compose.yaml` :

    TEST_DATABASE_URL=postgresql://cetolog:cetolog@localhost:5433/cetolog \
        uv run --no-sync pytest tests/test_catalogue.py

Tout se passe dans une base à part (`cetolog_test_catalogue`), créée puis
supprimée : la base du catalogue n'est pas touchée. Il faut le droit CREATEDB.
"""

import os

import numpy as np
import pytest

URL = os.environ.get("TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not URL, reason="TEST_DATABASE_URL absente")
BASE_DE_TEST = "cetolog_test_catalogue"


@pytest.fixture
def catalogue():
    from sqlalchemy import create_engine, make_url, text

    from backend.api.catalogue import Catalogue
    from backend.models import Base

    admin = create_engine(URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as connexion:
        connexion.execute(text(f"DROP DATABASE IF EXISTS {BASE_DE_TEST} WITH (FORCE)"))
        connexion.execute(text(f"CREATE DATABASE {BASE_DE_TEST}"))
    engine = create_engine(make_url(URL).set(database=BASE_DE_TEST))
    with engine.begin() as connexion:
        connexion.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
    Base.metadata.create_all(engine)
    yield Catalogue(engine, "test/v0")
    engine.dispose()
    with admin.connect() as connexion:
        connexion.execute(text(f"DROP DATABASE {BASE_DE_TEST} WITH (FORCE)"))
    admin.dispose()


def vecteur(*debut: float) -> np.ndarray:
    v = np.zeros(688, dtype=np.float32)
    v[: len(debut)] = debut
    return v / np.linalg.norm(v)


def test_meilleurs_individus_un_par_dauphin(catalogue):
    catalogue.ajouter("TUTR0001", "D", "a_loin.jpg", "s1", vecteur(0.0, 1.0))
    catalogue.ajouter("TUTR0001", "G", "a_proche.jpg", "s2", vecteur(1.0, 0.1))
    catalogue.ajouter("TUTR0002", "D", "b.jpg", "s3", vecteur(1.0, 0.5))
    catalogue.ajouter("TUTR0003", "D", "c.jpg", "s4", vecteur(0.0, 0.0, 1.0))

    meilleurs = catalogue.meilleurs_individus(vecteur(1.0), top_n=2)

    assert [m["individual"] for m in meilleurs] == ["TUTR0001", "TUTR0002"]
    # La photo la plus proche de chaque dauphin, et son score
    assert meilleurs[0]["original_filename"] == "a_proche.jpg"
    assert meilleurs[0]["side"] == "G"
    assert meilleurs[0]["score"] == pytest.approx(float(vecteur(1.0, 0.1)[0]))


def test_meilleurs_individus_a_egalite_par_code(catalogue):
    catalogue.ajouter("TUTR0009", "D", "z.jpg", "s1", vecteur(1.0))
    catalogue.ajouter("TUTR0002", "D", "y.jpg", "s2", vecteur(1.0))
    meilleurs = catalogue.meilleurs_individus(vecteur(1.0))
    assert [m["individual"] for m in meilleurs] == ["TUTR0002", "TUTR0009"]


def test_un_autre_modele_n_est_pas_vu(catalogue):
    from backend.api.catalogue import Catalogue

    catalogue.ajouter("TUTR0001", "D", "a.jpg", "s1", vecteur(1.0))
    autre = Catalogue(catalogue.engine, "autre/v1")
    assert autre.taille() == 0
    assert autre.meilleurs_individus(vecteur(1.0)) == []


def test_ajouter_refuse_un_sha256_deja_present(catalogue):
    from backend.api.catalogue import PhotoEnDouble

    premiere = catalogue.ajouter("TUTR0001", "D", "a.jpg", "s1", vecteur(1.0))
    with pytest.raises(PhotoEnDouble) as erreur:
        catalogue.ajouter("TUTR0002", "G", "copie.jpg", "s1", vecteur(1.0))
    assert erreur.value.photo_id == premiere["photo_id"]
    assert catalogue.taille() == 1


def test_lister_obtenir_supprimer(catalogue):
    a = catalogue.ajouter("TUTR0001", "D", "a.jpg", "s1", vecteur(1.0))
    b = catalogue.ajouter("TUTR0001", "G", "b.jpg", "s2", vecteur(0.0, 1.0))

    assert [p["photo_id"] for p in catalogue.lister()] == [a["photo_id"], b["photo_id"]]
    assert [p["photo_id"] for p in catalogue.lister(limit=1, offset=1)] == [
        b["photo_id"]
    ]
    assert catalogue.obtenir(a["photo_id"])["individual"] == "TUTR0001"

    assert catalogue.supprimer(a["photo_id"]) is True
    assert catalogue.supprimer(a["photo_id"]) is False
    assert catalogue.obtenir(a["photo_id"]) is None
    # L'empreinte est partie avec la photo
    assert catalogue.taille() == 1
