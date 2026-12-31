"""L'API sans base ni vrai modèle : la clé, les photos reçues, l'identification."""

import re
from types import SimpleNamespace

import numpy as np
import pytest

pytest.importorskip("fastapi")
from helpers import FakeModel, photo, running_api, vector

from backend.api import main
from backend.api.dependencies import MAX_PHOTOS
from backend.api.services.catalogue import References
from dorsalmatch.match import Candidate

KEY = {"X-API-Key": "secret"}


class FakeCatalogue:
    """Trois photos de deux dauphins. TUTR0001 ressemble à une photo rouge."""

    def load_references(self):
        photos = [
            SimpleNamespace(
                id=number,
                code=code,
                side="D",
                original_filename=f"{number}.jpg",
                session_id=None,
                local_number=None,
            )
            for number, code in enumerate(["TUTR0001", "TUTR0002", "TUTR0001"], 1)
        ]
        return References(photos, np.array([vector(0, 1), vector(1, 1), vector(1)]))

    def size(self):
        return 3


@pytest.fixture
def api(monkeypatch):
    monkeypatch.setenv("API_KEY", "secret")
    with running_api(model=FakeModel(), catalogue=FakeCatalogue()) as api:
        yield api


def send(api, route, *files):
    files = files or [("a.jpg", photo(), "image/jpeg")]
    return api.post(route, files=[("files", file) for file in files], headers=KEY)


def test_every_route_needs_the_key(api):
    """Toutes, même celles qu'on ajoutera : seule la sonde de Clever s'en passe."""
    open_routes = set()
    for path, methods in main.app.openapi()["paths"].items():
        url = re.sub(r"{\w+}", "1", path)
        for method in methods:
            for headers in ({}, {"X-API-Key": "mauvaise"}):
                if api.request(method, url, headers=headers).status_code != 401:
                    open_routes.add(path)
    assert open_routes == {"/health"}


def test_bad_uploads_are_refused(api):
    good = ("a.jpg", photo(), "image/jpeg")
    assert send(api, "/identify", ("a.gif", b"GIF89a", "image/gif")).status_code == 415
    assert send(api, "/identify", ("a.jpg", b"abime", "image/jpeg")).status_code == 422
    assert send(api, "/identify", *[good] * (MAX_PHOTOS + 1)).status_code == 413


def test_the_docs_let_you_choose_files():
    """Avec `format: binary` ; sinon, `/docs` attend du texte et rien ne marche."""
    body = main.app.openapi()["components"]["schemas"]["Body_identify_identify_post"]
    assert body["properties"]["files"]["items"]["format"] == "binary"


def test_identify_gives_each_dolphin_once_with_its_best_photo(api):
    (result,) = send(api, "/identify").json()["results"]

    assert [(m["individual"], m["photo_id"]) for m in result["matches"]] == [
        ("TUTR0001", 3),
        ("TUTR0002", 2),
    ]


def test_identify_answers_photo_by_photo(api):
    files = [("a.jpg", photo(255), "image/jpeg"), ("b.jpg", photo(0), "image/jpeg")]
    results = send(api, "/identify", *files).json()["results"]

    best = [
        (result["filename"], result["matches"][0]["photo_id"]) for result in results
    ]
    assert best == [("a.jpg", 3), ("b.jpg", 1)]


def test_the_ranking_comes_from_dorsalmatch(api, monkeypatch):
    """Changer la règle dans dorsalmatch change la réponse de l'API."""
    monkeypatch.setattr(
        "backend.api.services.catalogue.rank",
        lambda *args, **options: [Candidate("RÈGLE", 0.5, row=1)],
    )
    (result,) = send(api, "/identify").json()["results"]

    (match,) = result["matches"]
    assert (match["individual"], match["score"], match["photo_id"]) == ("RÈGLE", 0.5, 2)


def test_without_database_the_api_still_starts(api):
    main.app.state.catalogue = None

    assert api.get("/health").json()["database"] == "absente"
    assert send(api, "/identify").status_code == 503
