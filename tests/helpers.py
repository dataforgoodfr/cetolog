"""Ce que plusieurs tests utilisent : un faux modèle, de fausses photos."""

import io
from contextlib import contextmanager

import numpy as np
from PIL import Image

from dorsalmatch.embed import to_pixels


class FakeModel:
    """Le même calcul à chaque fois : l'empreinte dépend du rouge de la photo."""

    def embed(self, images):
        rows = np.zeros((len(images), 688), dtype=np.float32)
        rows[:, 0] = [to_pixels(image, size=8)[0, 0, 0] for image in images]
        rows[:, 1] = 0.1
        return rows / np.linalg.norm(rows, axis=1, keepdims=True)


def photo(red: int = 255) -> bytes:
    """Une photo JPEG unie, plus ou moins rouge."""
    buffer = io.BytesIO()
    Image.new("RGB", (40, 30), (red, 0, 0)).save(buffer, format="JPEG")
    return buffer.getvalue()


def vector(*start: float) -> np.ndarray:
    """Une empreinte de norme 1 qui commence par ces nombres, puis des zéros."""
    v = np.zeros(688, dtype=np.float32)
    v[: len(start)] = start
    return v / np.linalg.norm(v)


@contextmanager
def running_api(**services):
    """L'API avec ces services à la place des vrais, le temps d'un test."""
    from fastapi.testclient import TestClient

    from backend.api import main

    for name, service in services.items():
        setattr(main.app.state, name, service)
    try:
        with TestClient(main.app) as client:
            yield client
    finally:
        for name in services:
            setattr(main.app.state, name, None)
