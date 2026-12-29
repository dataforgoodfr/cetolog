"""Ce qui tourne en prod dans dorsalmatch, et la mesure de la baseline."""

import subprocess
import sys

import numpy as np
import pandas as pd
import pytest
from PIL import Image

from dorsalmatch import load_recipe, rank
from dorsalmatch.embed import check_file, to_pixels


def unit(*rows):
    vectors = np.array(rows, dtype=np.float32)
    return vectors / np.linalg.norm(vectors, axis=1, keepdims=True)


# Le classement


def test_each_dolphin_appears_once_with_its_closest_photo():
    catalogue = unit([0, 1], [1, 0], [1, 1])
    ranking = rank(unit([1, 0]), catalogue, ["A", "A", "B"])

    assert [candidate.dolphin for candidate in ranking] == ["A", "B"]
    assert [candidate.score for candidate in ranking] == pytest.approx([1.0, 2**-0.5])
    assert [candidate.row for candidate in ranking] == [1, 2]


def test_all_the_photos_of_an_animal_count():
    """B ne ressemble pas à la première photo, mais il est identique à la seconde."""
    ranking = rank(unit([1, 0], [0, 1]), unit([1, 0.5], [0, 1]), ["A", "B"])

    assert [candidate.dolphin for candidate in ranking] == ["B", "A"]


def test_a_tie_is_sorted_by_name():
    """Même à un bruit de calcul près, qui change selon la machine."""
    catalogue = np.array([[1.0000005, 0], [1.0000001, 0]], dtype=np.float32)
    ranking = rank(unit([1, 0]), catalogue, ["B", "A"])

    assert [candidate.dolphin for candidate in ranking] == ["A", "B"]


def test_score_on_catalogue():
    pytest.importorskip("sklearn")
    from dorsalmatch.lab.evaluate import score_on_catalogue

    catalogue = pd.DataFrame(
        {"individu": ["A", "B", "C", "illisible"], "cote": ["D", "D", "D", ""]}
    )
    catalogue_embeddings = unit([1, 0], [0, 1], [-1, 0], [1, 0.4])
    photos = pd.DataFrame(
        {"individu": ["A", "B", "C", "A"], "cote": ["D", "D", "D", "G"]}
    )
    embeddings = unit(
        [1, 0.4],  # A : trouvé au rang 1, « illisible » ne compte pas
        [1, 0.4],  # B : rang 2, derrière A
        [-1, 0],  # C : la photo du catalogue elle-même, écartée
        [1, 0.4],  # A à gauche : pas de gauche au catalogue, écartée
    )

    scores = score_on_catalogue(photos, embeddings, catalogue, catalogue_embeddings)

    assert scores == {"photos": 2, "top-1": 1, "top-10": 2}


# Le modèle


def test_pixels_stay_between_0_and_1():
    """Les normaliser en plus fausserait les empreintes, sans aucune erreur."""
    pixels = to_pixels(Image.new("RGB", (50, 20), (255, 0, 51)), size=768)

    assert pixels.shape == (3, 768, 768)
    assert pixels.max(axis=(1, 2)) == pytest.approx([1.0, 0.0, 0.2])


def test_another_model_file_is_refused(tmp_path):
    path = tmp_path / "model.onnx"
    path.write_bytes(b"pas le bon modele")

    with pytest.raises(ValueError, match="sha256"):
        check_file(path, load_recipe().sha256)


def test_prod_does_not_load_the_lab():
    """L'image Docker n'a ni PyTorch, ni scikit-learn, ni lab/."""
    code = (
        "import sys, dorsalmatch; "
        "forbidden = {'torch', 'sklearn', 'pandas', 'dorsalmatch.lab'}; "
        "print(*forbidden & set(sys.modules))"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], check=True, capture_output=True, text=True
    )
    assert result.stdout.strip() == ""
