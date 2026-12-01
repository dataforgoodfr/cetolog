import numpy as np
import pytest

import dorsalmatch
from pipeline import embeddings

MANIFEST = "livraison,individu,cote,fichier_origine,sha256\n"


# Faux modèle : la photo en [1, 0], son miroir en [0, 1]
class FakeEmbedder:
    def __init__(self):
        self.calls = 0

    def embed_views(self, images):
        self.calls += 1
        return np.tile([1.0, 0.0], (len(images), 1)), np.tile(
            [0.0, 1.0], (len(images), 1)
        )


# Une livraison de trois photos : une droite, une gauche, une sans côté
@pytest.fixture
def delivery(tmp_path):
    manifests = tmp_path / "curated" / "catalogue" / "manifests"
    manifests.mkdir(parents=True)
    manifest = manifests / "l1.csv"
    rows = [("IND1", "D", "a.jpg"), ("IND1", "G", "b.jpg"), ("IND2", "", "c.jpg")]
    manifest.write_text(
        MANIFEST + "".join(f"l1,{i},{s},{f},x\n" for i, s, f in rows),
        encoding="utf-8",
    )
    for individual, _, name in rows:
        photo = tmp_path / "curated" / "catalogue" / "photos" / "l1" / individual
        photo.mkdir(parents=True, exist_ok=True)
        (photo / name).write_bytes(b"")
    return manifest


def output(tmp_path):
    return tmp_path / "derived" / "embeddings" / "catalogue" / "l1"


def test_orient_swaps_the_views_of_left_photos_only():
    plain, mirrored = np.array([[1.0], [2.0], [3.0]]), np.array([[4.0], [5.0], [6.0]])
    right, left = embeddings.orient(plain, mirrored, ["D", "G", ""])
    assert right.tolist() == [[1.0], [5.0], [3.0]]
    assert left.tolist() == [[4.0], [2.0], [6.0]]


def test_embed_delivery_writes_both_sides_and_their_combination(tmp_path, delivery):
    embeddings.embed_delivery(FakeEmbedder(), "m", delivery, "catalogue", tmp_path)

    right = np.load(output(tmp_path) / "D_m.npy")
    left = np.load(output(tmp_path) / "G_m.npy")
    assert right.tolist() == [[1, 0], [0, 1], [1, 0]]
    assert left.tolist() == [[0, 1], [1, 0], [0, 1]]
    assert np.load(output(tmp_path) / "m.npy") == pytest.approx(
        dorsalmatch.combine(right, left)
    )


def test_embed_delivery_skips_the_model_once_both_sides_exist(tmp_path, delivery):
    embedder = FakeEmbedder()
    embeddings.embed_delivery(embedder, "m", delivery, "catalogue", tmp_path)
    embeddings.embed_delivery(embedder, "m", delivery, "catalogue", tmp_path)
    assert embedder.calls == 1


def test_embed_delivery_rebuilds_the_combination_from_both_sides(tmp_path, delivery):
    embedder = FakeEmbedder()
    embeddings.embed_delivery(embedder, "m", delivery, "catalogue", tmp_path)
    combined = output(tmp_path) / "m.npy"
    expected = np.load(combined)
    combined.unlink()

    embeddings.embed_delivery(embedder, "m", delivery, "catalogue", tmp_path)
    assert embedder.calls == 1
    assert np.load(combined) == pytest.approx(expected)


def test_embed_delivery_keeps_an_existing_combination(tmp_path, delivery):
    output(tmp_path).mkdir(parents=True)
    np.save(output(tmp_path) / "m.npy", np.zeros((3, 2)))
    embeddings.embed_delivery(FakeEmbedder(), "m", delivery, "catalogue", tmp_path)
    assert not np.load(output(tmp_path) / "m.npy").any()
