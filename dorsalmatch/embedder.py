from __future__ import annotations

import os

# GPU Apple : repli sur le CPU pour les opérations manquantes
os.environ.setdefault("PYTORCH_ENABLE_MPS_FALLBACK", "1")

from pathlib import Path

import numpy as np
import torch
import torch.nn.functional as F
from PIL import Image

from dorsalmatch.match import combine
from dorsalmatch.models import MODELS


# Le GPU Apple si possible, sinon CUDA, sinon le CPU
def pick_device() -> str:
    if torch.backends.mps.is_available():
        return "mps"
    if torch.cuda.is_available():
        return "cuda"
    return "cpu"


# Embedder("cetaceanet").embed(["a.jpg", "b.jpg"])
class Embedder:
    def __init__(self, name: str = "cetaceanet"):
        if name not in MODELS:
            raise ValueError(
                f"Modèle inconnu : {name}. Modèles disponibles : {', '.join(MODELS)}"
            )
        build_network, self.preprocessing = MODELS[name]
        self.name = name
        self.device = pick_device()
        self.network = build_network().to(self.device).eval()

    # Vecteurs de norme 1 : cosinus = produit scalaire.
    # Moyenne de la photo et de son miroir.
    def embed(
        self, images: list[str | Path | Image.Image], batch_size: int = 8
    ) -> np.ndarray:
        return combine(*self.embed_views(images, batch_size))

    # La photo et son miroir, séparément, chacun de norme 1
    @torch.no_grad()
    def embed_views(
        self, images: list[str | Path | Image.Image], batch_size: int = 8
    ) -> tuple[np.ndarray, np.ndarray]:
        plains, mirrors = [], []
        for start in range(0, len(images), batch_size):
            # Sans rotation EXIF
            opened = [
                image if isinstance(image, Image.Image) else Image.open(image)
                for image in images[start : start + batch_size]
            ]
            tensors = torch.stack(
                [self.preprocessing(image.convert("RGB")) for image in opened]
            ).to(self.device)
            plains.append(F.normalize(self.network(tensors).float(), dim=1).cpu())
            mirrors.append(
                F.normalize(self.network(tensors.flip(-1)).float(), dim=1).cpu()
            )

        return torch.cat(plains).numpy(), torch.cat(mirrors).numpy()
