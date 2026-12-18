"""Charge les empreintes du catalogue en base, depuis les .npy déjà calculés.

Aucune photo n'est relue : `photos.csv` et `cetaceanet.npy` de
`data/derived/embeddings/catalogue/<livraison>/` (une ligne = une photo).
Relancer ne change rien : un dauphin est repris par son code, une photo par
son sha256 et son dauphin, une empreinte par (photo, modèle).

Depuis la racine du dépôt, une fois la base créée (`alembic upgrade head`) :

    DATABASE_URL=postgresql://cetolog:cetolog@localhost:5433/cetolog \
        uv run --group api python -m backend.api.charger_catalogue
"""

from __future__ import annotations

import argparse
import os
from pathlib import Path

import numpy as np
import pandas as pd
from sqlalchemy import create_engine, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from backend.api.modele import DIMENSION, NOM
from backend.models import Embedding, Individual, Photo

DATA = Path(__file__).resolve().parents[2] / "data"
LIVRAISON = "2026-11-06_catalogue_tt"
FICHIER = "cetaceanet.npy"  # empreintes de dorsalmatch, identiques à l'ONNX
LOT = 500


def charger(
    url: str, livraison: str = LIVRAISON, data: Path = DATA, modele: str = NOM
) -> dict:
    dossier = data / "derived" / "embeddings" / "catalogue" / livraison
    photos = pd.read_csv(dossier / "photos.csv", dtype=str)
    vecteurs = np.load(dossier / FICHIER).astype(np.float32)
    if vecteurs.shape != (len(photos), DIMENSION):
        raise ValueError(f"{FICHIER} : {vecteurs.shape}, {len(photos)} photos")
    photos = photos.astype(object).where(photos.notna(), None)

    # Le même fichier rangé sous plusieurs dauphins : à corriger à la source
    en_conflit = photos.groupby("sha256")["individu"].nunique()
    en_conflit = sorted(en_conflit[en_conflit > 1].index)

    engine = create_engine(url.replace("postgres://", "postgresql://", 1))
    ajoutees = reprises = 0
    with Session(engine) as session, session.begin():
        session.execute(
            insert(Individual)
            .values([{"code": code} for code in sorted(set(photos["individu"]))])
            .on_conflict_do_nothing()
        )
        ids = dict(session.execute(select(Individual.code, Individual.id)).all())
        existantes = {
            (sha, individu): photo
            for photo, sha, individu in session.execute(
                select(Photo.id, Photo.sha256, Photo.individual_id)
            ).all()
        }

        photo_ids = []
        for ligne in photos.itertuples(index=False):
            cle = (ligne.sha256, ids[ligne.individu])
            if cle in existantes:
                reprises += 1
            else:
                photo = Photo(
                    delivery=ligne.livraison,
                    original_filename=ligne.fichier_origine,
                    individual_id=ids[ligne.individu],
                    side=ligne.cote,
                    sha256=ligne.sha256,
                )
                session.add(photo)
                session.flush()
                existantes[cle] = photo.id
                ajoutees += 1
            photo_ids.append(existantes[cle])

        # Une ligne en double dans le csv (même photo, même dauphin) : une empreinte
        lignes = dict(zip(photo_ids, vecteurs, strict=True))
        lignes = [
            {"photo_id": pid, "model": modele, "vector": vecteur}
            for pid, vecteur in lignes.items()
        ]
        empreintes = 0
        for debut in range(0, len(lignes), LOT):
            # rowcount vaut -1 avec psycopg : on compte les lignes renvoyées
            empreintes += len(
                session.execute(
                    insert(Embedding)
                    .values(lignes[debut : debut + LOT])
                    .on_conflict_do_nothing(index_elements=["photo_id", "model"])
                    .returning(Embedding.id)
                ).all()
            )
    return {
        "photos_csv": len(photos),
        "photos_ajoutees": ajoutees,
        "photos_reprises": reprises,
        "empreintes_ajoutees": empreintes,
        "sha256_sous_plusieurs_dauphins": len(en_conflit),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--livraison", default=LIVRAISON)
    parser.add_argument("--data", type=Path, default=DATA)
    args = parser.parse_args()
    for cle, valeur in charger(
        os.environ["DATABASE_URL"], args.livraison, args.data
    ).items():
        print(f"{cle} : {valeur}")


if __name__ == "__main__":
    main()
