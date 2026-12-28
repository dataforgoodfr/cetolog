import io

import numpy as np
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient
from PIL import Image

from backend.api import main
from backend.api.modele import DIMENSION, pretraiter, verifier


class FauxModele:
    """Empreinte déterministe : sa direction dépend du rouge du premier pixel."""

    def empreintes(self, images):
        lignes = np.zeros((len(images), DIMENSION))
        lignes[:, 0] = [pretraiter(image)[0, 0, 0] for image in images]
        lignes[:, 1] = 0.1
        return lignes / np.linalg.norm(lignes, axis=1, keepdims=True)


class FauxCatalogue:
    """Le catalogue en mémoire : même interface que `backend.api.catalogue`."""

    def __init__(self):
        self.photos = {}

    def taille(self):
        return len(self.photos)

    def meilleurs_individus(self, vecteur, top_n=10):
        meilleurs = {}
        for photo_id, (code, side, nom, _, v) in self.photos.items():
            score = float(v @ vecteur)
            if code not in meilleurs or score > meilleurs[code]["score"]:
                meilleurs[code] = {
                    "individual": code,
                    "score": score,
                    "photo_id": photo_id,
                    "side": side,
                    "original_filename": nom,
                }
        tries = sorted(meilleurs.values(), key=lambda m: (-m["score"], m["individual"]))
        return tries[:top_n]

    def ajouter(self, code, side, nom, sha256, vecteur):
        from backend.api.catalogue import PhotoEnDouble

        for photo_id, photo in self.photos.items():
            if photo[3] == sha256:
                raise PhotoEnDouble(photo_id)
        photo_id = len(self.photos) + 1
        self.photos[photo_id] = (code, side, nom, sha256, vecteur)
        return self.obtenir(photo_id)

    def supprimer(self, photo_id):
        return self.photos.pop(photo_id, None) is not None

    def lister(self, limit=100, offset=0):
        return [self.obtenir(i) for i in sorted(self.photos)[offset : offset + limit]]

    def obtenir(self, photo_id):
        if photo_id not in self.photos:
            return None
        code, side, nom, sha256, _ = self.photos[photo_id]
        return {
            "photo_id": photo_id,
            "individual": code,
            "side": side,
            "original_filename": nom,
            "delivery": "api",
            "sha256": sha256,
        }


def photo(couleur=(10, 120, 200), format_="JPEG") -> bytes:
    tampon = io.BytesIO()
    Image.new("RGB", (40, 30), couleur).save(tampon, format=format_)
    return tampon.getvalue()


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv("API_KEY", "secret")
    monkeypatch.delenv("DATABASE_URL", raising=False)
    main.app.state.modele = FauxModele()
    main.app.state.catalogue = FauxCatalogue()
    with TestClient(main.app) as client:
        yield client
    main.app.state.modele = None
    main.app.state.catalogue = None


CLE = {"X-API-Key": "secret"}


def ajouter(client, nom, couleur, code, side="D"):
    return client.post(
        "/catalogue",
        files={"file": (nom, photo(couleur), "image/jpeg")},
        data={"individual": code, "side": side},
        headers=CLE,
    )


def test_pretraiter_garde_les_pixels_entre_0_et_1():
    tableau = pretraiter(Image.new("RGB", (50, 20), (255, 0, 51)))
    assert tableau.shape == (3, 768, 768)
    assert tableau.dtype == np.float32
    # Pas de normalisation ImageNet ici : elle est dans le graphe ONNX
    assert tableau[0].max() == pytest.approx(1.0)
    assert tableau[2].max() == pytest.approx(0.2)


def test_verifier_refuse_un_autre_fichier(tmp_path):
    fichier = tmp_path / "modele.onnx"
    fichier.write_bytes(b"pas le bon modele")
    with pytest.raises(ValueError, match="SHA-256"):
        verifier(fichier)


def test_health_sans_cle(client):
    reponse = client.get("/health")
    assert reponse.status_code == 200
    assert reponse.json()["dimension"] == DIMENSION
    assert reponse.json()["loaded"] is True


def test_embed_exige_la_cle(client):
    fichiers = [("files", ("a.jpg", photo(), "image/jpeg"))]
    assert client.post("/embed", files=fichiers).status_code == 401
    entetes = {"X-API-Key": "mauvaise"}
    assert client.post("/embed", files=fichiers, headers=entetes).status_code == 401


def test_embed_une_empreinte_par_photo(client):
    fichiers = [
        ("files", ("a.jpg", photo(), "image/jpeg")),
        ("files", ("b.png", photo((200, 0, 0), "PNG"), "image/png")),
    ]
    reponse = client.post("/embed", files=fichiers, headers={"X-API-Key": "secret"})
    assert reponse.status_code == 200
    corps = reponse.json()
    assert [e["filename"] for e in corps["embeddings"]] == ["a.jpg", "b.png"]
    for entree in corps["embeddings"]:
        assert len(entree["embedding"]) == DIMENSION
        assert np.linalg.norm(entree["embedding"]) == pytest.approx(1.0)


@pytest.mark.parametrize(
    ("fichier", "code"),
    [
        (("a.gif", b"GIF89a", "image/gif"), 415),
        (("a.jpg", b"pas une photo", "image/jpeg"), 422),
    ],
)
def test_embed_refuse_les_mauvais_fichiers(client, fichier, code):
    reponse = client.post(
        "/embed", files=[("files", fichier)], headers={"X-API-Key": "secret"}
    )
    assert reponse.status_code == code


def test_embed_limite_le_nombre_de_photos(client):
    fichiers = [
        ("files", (f"{i}.jpg", photo(), "image/jpeg"))
        for i in range(main.MAX_PHOTOS + 1)
    ]
    reponse = client.post("/embed", files=fichiers, headers={"X-API-Key": "secret"})
    assert reponse.status_code == 413


def test_sans_cle_l_api_refuse_de_demarrer(monkeypatch):
    monkeypatch.delenv("API_KEY", raising=False)
    monkeypatch.delenv("API_SANS_CLE", raising=False)
    with pytest.raises(RuntimeError, match="API_KEY"):
        main.cle_configuree()
    monkeypatch.setenv("API_SANS_CLE", "1")
    assert main.cle_configuree() is None


def test_health_donne_la_taille_du_catalogue(client):
    ajouter(client, "a.jpg", (10, 0, 0), "TUTR0001")
    corps = client.get("/health").json()
    assert corps["database"] == "ok"
    assert corps["catalogue"] == 1


def test_catalogue_ajouter_lire_supprimer(client):
    reponse = ajouter(client, "a.jpg", (10, 0, 0), "TUTR0001", "G")
    assert reponse.status_code == 201
    photo_id = reponse.json()["photo_id"]
    assert reponse.json()["individual"] == "TUTR0001"
    assert reponse.json()["side"] == "G"

    assert client.get(f"/catalogue/{photo_id}", headers=CLE).json()["sha256"]
    liste = client.get("/catalogue", headers=CLE).json()
    assert liste["total"] == 1
    assert [p["photo_id"] for p in liste["photos"]] == [photo_id]

    assert client.delete(f"/catalogue/{photo_id}", headers=CLE).status_code == 200
    assert client.get(f"/catalogue/{photo_id}", headers=CLE).status_code == 404
    assert client.delete(f"/catalogue/{photo_id}", headers=CLE).status_code == 404


def test_catalogue_refuse_une_photo_deja_presente(client):
    premiere = ajouter(client, "a.jpg", (10, 0, 0), "TUTR0001").json()
    reponse = ajouter(client, "copie.jpg", (10, 0, 0), "TUTR0002")
    assert reponse.status_code == 409
    assert reponse.json()["detail"]["photo_id"] == premiere["photo_id"]


def test_catalogue_refuse_un_autre_cote(client):
    assert ajouter(client, "a.jpg", (10, 0, 0), "TUTR0001", "X").status_code == 422


def test_identify_un_classement_par_photo(client):
    ajouter(client, "proche.jpg", (12, 0, 0), "TUTR0001")
    ajouter(client, "loin.jpg", (250, 0, 0), "TUTR0002")
    ajouter(client, "proche_aussi.jpg", (14, 0, 0), "TUTR0001")
    fichiers = [("files", ("q.jpg", photo((10, 0, 0)), "image/jpeg"))]
    reponse = client.post("/identify?top_n=5", files=fichiers, headers=CLE)
    assert reponse.status_code == 200
    (resultat,) = reponse.json()["results"]
    assert resultat["filename"] == "q.jpg"
    dauphins = [m["individual"] for m in resultat["matches"]]
    # Un dauphin une seule fois, le plus proche d'abord
    assert dauphins == ["TUTR0001", "TUTR0002"]


def test_identify_limite_top_n(client):
    fichiers = [("files", ("q.jpg", photo(), "image/jpeg"))]
    reponse = client.post("/identify?top_n=0", files=fichiers, headers=CLE)
    assert reponse.status_code == 422


@pytest.mark.parametrize(
    ("methode", "route"),
    [("post", "/identify"), ("get", "/catalogue"), ("delete", "/catalogue/1")],
)
def test_catalogue_exige_la_cle(client, methode, route):
    assert getattr(client, methode)(route).status_code == 401


def test_sans_base_le_catalogue_repond_503(client):
    main.app.state.catalogue = None
    assert client.get("/catalogue", headers=CLE).status_code == 503
    assert client.get("/health").json()["database"] == "absente"
    # /embed n'a pas besoin de la base
    fichiers = [("files", ("a.jpg", photo(), "image/jpeg"))]
    assert client.post("/embed", files=fichiers, headers=CLE).status_code == 200
