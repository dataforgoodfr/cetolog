from __future__ import annotations

import argparse
import csv
from pathlib import Path

import numpy as np

from dorsalmatch import combine

# CONSTANTES
DATA = Path("data")
KINDS = ("catalogue", "historique", "best_of")
MODELS = ["cetaceanet"]
COLUMNS = ["livraison", "individu", "cote", "fichier_origine", "sha256"]


# 1. Les photos du manifeste présentes dans curated/
def read_photos(manifest: Path, kind: str, data: Path) -> list[dict]:
    with open(manifest, encoding="utf-8") as file:
        rows = list(csv.DictReader(file))

    photos_folder = data / "curated" / kind / "photos" / manifest.stem
    kept = []
    for row in rows:
        path = photos_folder / row["individu"] / row["fichier_origine"]
        if path.exists():
            kept.append({**row, "chemin": path})
        else:
            print(f"  photo manquante, ignorée : {path}")

    return kept


# 2. Chaque photo vue comme une droite, puis comme une gauche.
# Une gauche retournée devient une droite, et inversement.
# Sans côté : la photo est rangée comme une droite.
def orient(
    plain: np.ndarray, mirrored: np.ndarray, sides: list[str]
) -> tuple[np.ndarray, np.ndarray]:
    is_left = np.array([side == "G" for side in sides])[:, None]
    return np.where(is_left, mirrored, plain), np.where(is_left, plain, mirrored)


# 3. Les empreintes d'une livraison : D_<model>.npy, G_<model>.npy, puis <model>.npy
def embed_delivery(embedder, model: str, manifest: Path, kind: str, data: Path) -> None:
    output = data / "derived" / "embeddings" / kind / manifest.stem
    right_file, left_file = output / f"D_{model}.npy", output / f"G_{model}.npy"
    combined_file = output / f"{model}.npy"

    if right_file.exists() and left_file.exists():
        print(f"{kind}/{manifest.stem} : {model} déjà calculé par côté")
    else:
        rows = read_photos(manifest, kind, data)
        print(f"{kind}/{manifest.stem} : {len(rows)} photos avec {model}", flush=True)
        plain, mirrored = embedder.embed_views([row["chemin"] for row in rows])
        right, left = orient(plain, mirrored, [row["cote"] for row in rows])

        # Empreintes en dernier : un calcul coupé est refait
        output.mkdir(parents=True, exist_ok=True)
        with open(output / "photos.csv", "w", newline="", encoding="utf-8") as file:
            writer = csv.DictWriter(file, fieldnames=COLUMNS, extrasaction="ignore")
            writer.writeheader()
            writer.writerows(rows)
        np.save(right_file, right)
        np.save(left_file, left)

    # Jamais écrasé : celui déjà utilisé par la démo reste en place
    if not combined_file.exists():
        np.save(combined_file, combine(np.load(right_file), np.load(left_file)))


# 4. Toutes les livraisons, modèle par modèle
def run(
    models: list[str] = MODELS, data: Path = DATA, kinds: tuple[str, ...] = KINDS
) -> None:
    from dorsalmatch import Embedder

    for model in models:
        embedder = Embedder(model)
        for kind in kinds:
            for manifest in sorted(
                (data / "curated" / kind / "manifests").glob("*.csv")
            ):
                embed_delivery(embedder, model, manifest, kind, data)


# 5. La ligne de commande
def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Calcule les empreintes des photos, modèle par modèle."
    )
    parser.add_argument(
        "models",
        nargs="*",
        default=MODELS,
        help=f"modèles à utiliser (défaut : {' '.join(MODELS)})",
    )
    parser.add_argument(
        "--kinds",
        nargs="+",
        default=KINDS,
        choices=KINDS,
        help=f"types de livraison à traiter (défaut : {' '.join(KINDS)})",
    )
    parser.add_argument(
        "--data", type=Path, default=DATA, help=f"dossier des données (défaut : {DATA})"
    )
    return parser.parse_args(argv)


# uv run --group ml python -m pipeline.embeddings
# uv run --group ml python -m pipeline.embeddings miewid --kinds catalogue historique
if __name__ == "__main__":
    args = parse_args()
    run(args.models, data=args.data, kinds=tuple(args.kinds))
