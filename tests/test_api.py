import io

import numpy as np
import pytest

pytest.importorskip("fastapi")
pytest.importorskip("python_multipart")

from fastapi.testclient import TestClient
from PIL import Image

import dorsalmatch
from api import main


# Faux modèle : ni poids ni torch. Garde les photos reçues
class FakeEmbedder:
    name = "cetaceanet"

    def __init__(self):
        self.received = []

    def embed(self, images):
        self.received += images
        return np.array([[0.6, 0.8]], dtype=np.float32)


@pytest.fixture
def embedder(monkeypatch):
    fake = FakeEmbedder()
    monkeypatch.setitem(vars(dorsalmatch), "Embedder", lambda name: fake)
    return fake


@pytest.fixture
def client(embedder):
    with TestClient(main.app) as client:
        yield client


def jpeg(size=(40, 20), **options) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", size, (90, 120, 150)).save(buffer, "JPEG", **options)
    return buffer.getvalue()


def test_health(client):
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "model": "cetaceanet"}


def test_embed_returns_the_embedding(client):
    response = client.post("/embed", files={"file": ("photo.jpg", jpeg())})
    assert response.status_code == 200
    body = response.json()
    assert body["model"] == "cetaceanet"
    assert body["dimension"] == 2
    assert body["embedding"] == pytest.approx([0.6, 0.8])


# Les empreintes du catalogue sont calculées sans rotation EXIF
def test_embed_ignores_the_exif_rotation(client, embedder):
    exif = Image.Exif()
    exif[0x0112] = 6  # Orientation : quart de tour
    photo = jpeg(size=(40, 20), exif=exif)
    client.post("/embed", files={"file": ("photo.jpg", photo)})
    assert embedder.received[0].size == (40, 20)


@pytest.mark.parametrize("content", [b"pas une image", jpeg((400, 400))[:-200], b""])
def test_embed_refuses_an_unreadable_photo(client, embedder, content):
    response = client.post("/embed", files={"file": ("photo.jpg", content)})
    assert response.status_code == 400
    assert embedder.received == []


def test_embed_refuses_a_photo_over_the_limit(client, embedder, monkeypatch):
    monkeypatch.setattr(main, "MAX_BYTES", 10)
    response = client.post("/embed", files={"file": ("photo.jpg", jpeg())})
    assert response.status_code == 413
    assert embedder.received == []
