"""Non-régression : les vraies photos donnent-elles toujours les mêmes résultats ?

La référence a été calculée le 6 novembre 2026, avant la refacto, avec PyTorch. Ces
données ne sont pas dans Git : sans le dossier `data/`, les tests sont sautés.

    uv run --group api pytest tests/test_regression.py
"""

import hashlib
from pathlib import Path

import numpy as np
import pandas as pd
import pytest
from PIL import Image

pytest.importorskip("onnxruntime")
pytest.importorskip("sklearn")
import dorsalmatch
from dorsalmatch.lab.evaluate import score_on_catalogue

DATA = Path(__file__).parents[1] / "data"
CATALOGUE = DATA / "derived/embeddings/catalogue/2026-11-06_catalogue_tt"
HISTORY = DATA / "derived/embeddings/historique"
PHOTOS = DATA / "a_envoyer/miraceti-cetolog-data/best_of"

pytestmark = pytest.mark.skipif(
    not (CATALOGUE.is_dir() and HISTORY.is_dir() and PHOTOS.is_dir()),
    reason="données de Miraceti absentes",
)

# À changer seulement avec une nouvelle recette (dorsalmatch/recipe.yaml)
BASELINE = {"photos": 363, "top-1": 247, "top-10": 327}


def read(folder: Path) -> tuple[pd.DataFrame, np.ndarray]:
    """Les photos d'une livraison et leurs empreintes, ligne à ligne."""
    photos = pd.read_csv(folder / "photos.csv", dtype=str, keep_default_na=False)
    return photos, np.load(folder / "cetaceanet.npy")


@pytest.fixture(scope="module")
def history() -> tuple[pd.DataFrame, np.ndarray]:
    """Les 470 photos déjà reconnues par Miraceti."""
    folders = sorted(path for path in HISTORY.iterdir() if path.is_dir())
    photos, embeddings = zip(*map(read, folders), strict=True)
    return pd.concat(photos, ignore_index=True), np.vstack(embeddings)


def test_as_many_dolphins_are_found(history):
    assert score_on_catalogue(*history, *read(CATALOGUE)) == BASELINE


def test_photos_give_the_same_embeddings(history):
    photos, embeddings = history
    row_of = {sha256: row for row, sha256 in enumerate(photos["sha256"])}
    files, rows = [], []
    for path in sorted(PHOTOS.rglob("*.jpg")):
        row = row_of.get(hashlib.sha256(path.read_bytes()).hexdigest())
        if row is not None:
            files.append(path)
            rows.append(row)
        if len(files) == 5:  # environ une seconde par photo
            break
    assert len(files) == 5

    new = dorsalmatch.load().embed([Image.open(path) for path in files])

    cosines = (new * embeddings[rows]).sum(axis=1)
    assert cosines == pytest.approx(1, abs=1e-4)
