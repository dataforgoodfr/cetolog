"""Le modèle CetaceaNet en ONNX : chargement et calcul des empreintes.

Le fichier ONNX est celui exporté par Mandresy sur le Hub Hugging Face
(`cetaceanet/v0`) : mêmes empreintes que `dorsalmatch` (parité vérifiée le
17 décembre 2026 : cosinus 1,00000 sur 570 photos, mêmes rangs sur les 363
photos notées).

Attention : le graphe contient déjà la normalisation ImageNet et la moyenne
photo + miroir. Il attend des pixels entre 0 et 1 (RGB / 255), **sans**
normalisation. Normaliser avant l'appel donne des empreintes fausses, sans
erreur.
"""

from __future__ import annotations

import hashlib
import io
import os
from pathlib import Path

import numpy as np
from PIL import Image

# CONSTANTES
REPO = "mandresyandri/cetolog-stagging-ml"
FICHIER = "cetaceanet/v0/cetaceanet.onnx"
SHA256 = "7ee730598b15d7be679c471c62220a67c18e48f39b249d534b69bef287e6fa7d"
NOM = "cetaceanet/v0"
TAILLE = 768  # côté du carré d'entrée
DIMENSION = 688


def telecharger() -> Path:
    """Le fichier ONNX : `MODELE_ONNX` s'il est défini, sinon depuis le Hub."""
    if chemin := os.environ.get("MODELE_ONNX"):
        return Path(chemin)
    from huggingface_hub import hf_hub_download

    return Path(hf_hub_download(REPO, FICHIER))


def verifier(chemin: Path, attendu: str = SHA256) -> None:
    """Refuse un fichier dont l'empreinte SHA-256 n'est pas celle attendue."""
    sha = hashlib.sha256()
    with open(chemin, "rb") as fichier:
        for bloc in iter(lambda: fichier.read(1 << 20), b""):
            sha.update(bloc)
    if sha.hexdigest() != attendu:
        raise ValueError(f"{chemin} : SHA-256 {sha.hexdigest()}, attendu {attendu}")


def pretraiter(image: Image.Image) -> np.ndarray:
    """Une photo -> tableau (3, 768, 768) en float32, pixels entre 0 et 1.

    Comme `dorsalmatch` : carré 768 x 768 sans recadrage, bicubique.
    Pas de normalisation ici : elle est dans le graphe ONNX.
    """
    image = image.convert("RGB").resize((TAILLE, TAILLE), Image.BICUBIC)
    return (np.asarray(image, dtype=np.float32) / 255.0).transpose(2, 0, 1)


def lire(contenu: bytes) -> Image.Image:
    """Octets JPEG ou PNG -> image PIL 768 x 768 (erreur si illisible).

    Réduite dès la lecture : une requête de 20 photos ne garde pas 20 photos
    en pleine résolution en mémoire. Même redimensionnement que `pretraiter`,
    qui n'a ensuite plus rien à faire : les empreintes ne changent pas.
    """
    image = Image.open(io.BytesIO(contenu))
    image.load()
    return image.convert("RGB").resize((TAILLE, TAILLE), Image.BICUBIC)


class Modele:
    """Session ONNX Runtime chargée une fois, sur CPU."""

    def __init__(
        self,
        chemin: Path | None = None,
        threads: int | None = None,
        verification: bool = True,
    ):
        import onnxruntime as ort

        chemin = chemin or telecharger()
        if verification:  # `MODELE_SHA256` pour une autre version du modèle
            verifier(chemin, os.environ.get("MODELE_SHA256", SHA256))
        options = ort.SessionOptions()
        threads = threads or int(os.environ.get("ONNX_THREADS", "0"))
        if threads:
            options.intra_op_num_threads = threads
        self.session = ort.InferenceSession(
            str(chemin), options, providers=["CPUExecutionProvider"]
        )
        self.entree = self.session.get_inputs()[0].name
        self.sortie = self.session.get_outputs()[0].name

    def empreintes(self, images: list[Image.Image]) -> np.ndarray:
        """(N, 688), de norme 1. Une photo à la fois : sur CPU, les lots
        doublent la RAM sans aller plus vite."""
        lignes = [
            self.session.run([self.sortie], {self.entree: pretraiter(image)[None]})[0]
            for image in images
        ]
        return np.concatenate(lignes) if lignes else np.zeros((0, DIMENSION))
