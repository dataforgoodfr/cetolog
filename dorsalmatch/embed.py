"""Photo -> empreinte, avec le modèle ONNX de la recette. Sans PyTorch.

Une empreinte est une liste de nombres qui résume l'aileron. Deux photos du même
dauphin ont des empreintes proches.
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
from PIL import Image

from dorsalmatch.recipe import Recipe


class Model:
    """Le modèle, chargé une fois puis réutilisé."""

    def __init__(self, recipe: Recipe, threads: int = 0):
        """`threads` : 0 pour laisser ONNX choisir."""
        import onnxruntime

        path = download(recipe)
        check_file(path, recipe.sha256)

        options = onnxruntime.SessionOptions()
        options.intra_op_num_threads = threads
        self.recipe = recipe
        self.network = onnxruntime.InferenceSession(
            str(path), options, providers=["CPUExecutionProvider"]
        )

    def embed(self, images: list[Image.Image]) -> np.ndarray:
        """Une ligne par photo, de norme 1."""
        embeddings = np.zeros((len(images), self.recipe.dimension), dtype=np.float32)
        input_name = self.network.get_inputs()[0].name
        # Une photo à la fois : sur CPU, les lots doublent la mémoire sans gagner
        # de temps
        for line, image in enumerate(images):
            pixels = to_pixels(image, self.recipe.image_size)
            (output,) = self.network.run(None, {input_name: pixels[None]})
            embeddings[line] = output[0]
        return embeddings


def to_pixels(image: Image.Image, size: int) -> np.ndarray:
    """La photo telle que le modèle l'attend : (3, size, size), entre 0 et 1.

    Ne pas normaliser davantage : le fichier ONNX le fait déjà, comme la moyenne
    entre la photo et son miroir. Le faire deux fois fausserait les empreintes
    sans aucune erreur.
    """
    image = image.convert("RGB").resize((size, size), Image.Resampling.BICUBIC)
    pixels = np.asarray(image, dtype=np.float32) / 255
    return pixels.transpose(2, 0, 1)  # (hauteur, largeur, 3) -> (3, hauteur, largeur)


def download(recipe: Recipe) -> Path:
    """Le fichier du modèle, téléchargé une seule fois puis gardé en cache."""
    from huggingface_hub import hf_hub_download

    return Path(hf_hub_download(recipe.repo, recipe.file))


def check_file(path: Path, expected_sha256: str) -> None:
    """Refuse un fichier abîmé, ou qui n'est pas celui de la recette."""
    with path.open("rb") as file:
        sha256 = hashlib.file_digest(file, "sha256").hexdigest()
    if sha256 != expected_sha256:
        raise ValueError(f"{path} : sha256 {sha256}, attendu {expected_sha256}")
