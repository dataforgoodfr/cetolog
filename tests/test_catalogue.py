"""Le catalogue, sur un vrai Postgres (voir `conftest.py`)."""

import pytest

pytest.importorskip("fastapi")
from helpers import photo, vector

from backend.api.services.catalogue import Catalogue


def test_closest_reads_the_right_photo_of_each_dolphin(catalogue):
    catalogue.add("TUTR0001", "D", "loin.jpg", "s1", vector(0.0, 1.0))
    catalogue.add("TUTR0001", "G", "proche.jpg", "s2", vector(1.0, 0.1))
    catalogue.add("TUTR0002", "D", "b.jpg", "s3", vector(1.0, 0.5))
    catalogue.add("TUTR0003", "D", "c.jpg", "s4", vector(0.0, 0.0, 1.0))

    best = catalogue.load_references().closest(vector(1.0)[None], top=2)

    assert [candidate.individual for candidate in best] == ["TUTR0001", "TUTR0002"]
    assert (best[0].original_filename, best[0].side) == ("proche.jpg", "G")
    assert best[0].score == pytest.approx(float(vector(1.0, 0.1)[0]))


def test_embeddings_of_another_model_are_not_mixed(catalogue):
    catalogue.add("TUTR0001", "D", "a.jpg", "s1", vector(1.0))

    other = Catalogue(catalogue.engine, "autre/v1")

    assert other.size() == 0
    assert other.load_references().closest(vector(1.0)[None], top=10) == []


def test_add_read_delete(client):
    def add(name, code):
        file = (name, photo(), "image/jpeg")
        data = {"individual": code, "side": "G"}
        return client.post("/catalogue", files={"file": file}, data=data)

    assert add("a.jpg", "string").status_code == 422  # la valeur d'essai de /docs
    added = add("a.jpg", "TUTR0099").json()
    page = client.get("/catalogue?limit=1&offset=12").json()
    assert (page["total"], page["photos"]) == (13, [added])

    # La même photo, sous un autre nom et un autre dauphin
    copy = add("copie.jpg", "TUTR0098")
    assert copy.status_code == 409
    assert copy.json()["detail"]["photo_id"] == added["photo_id"]

    url = f"/catalogue/{added['photo_id']}"
    assert client.delete(url).status_code == 200
    assert client.get(url).status_code == 404
    assert client.get("/catalogue").json()["total"] == 12  # l'empreinte aussi
