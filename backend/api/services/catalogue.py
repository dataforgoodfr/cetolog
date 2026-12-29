"""Le catalogue en base (Postgres + pgvector) : ajout, lecture, matching.

Le catalogue, ce sont les photos `is_reference` de la table `photos` : celles des
sorties (`sessions.py`) n'y sont pas. `embeddings` contient leurs empreintes.

Matching : la base fournit les empreintes, `dorsalmatch.rank` classe les dauphins.
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from sqlalchemy import Engine, LargeBinary, Row, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from backend.api.errors import Conflict
from backend.api.schemas import CandidateWithFile, CataloguePhoto
from backend.database.models import Embedding, Individual, Photo
from dorsalmatch import rank

# Les photos ajoutées par l'API, sans livraison
API_DELIVERY = "api"


def _describe(photo: Photo, code: str | None) -> CataloguePhoto:
    return CataloguePhoto(
        photo_id=photo.id,
        individual=code,
        side=photo.side,
        original_filename=photo.original_filename,
        delivery=photo.delivery,
        sha256=photo.sha256,
    )


@dataclass(frozen=True)
class References:
    """Le catalogue chargé en mémoire, le temps d'une demande."""

    photos: list[Row]
    embeddings: np.ndarray  # une ligne par photo, dans le même ordre

    def closest(
        self,
        embeddings: np.ndarray,
        top: int,
        exclude_dolphin: tuple[int, int] | None = None,
    ) -> list[CandidateWithFile]:
        """Les `top` dauphins les plus proches, avec leur meilleure photo.

        - `embeddings` : toutes les photos d'un même animal, une ligne par photo ;
        - `exclude_dolphin` (sortie, numéro local) : ignorer ses propres photos, qui
          sont au catalogue s'il y est entré comme nouveau dauphin.
        """
        kept = [
            row
            for row, photo in enumerate(self.photos)
            if (photo.session_id, photo.local_number) != exclude_dolphin
        ]
        photos = [self.photos[row] for row in kept]
        ranking = rank(
            embeddings,
            self.embeddings[kept],
            [photo.code for photo in photos],
            top=top,
        )
        return [
            CandidateWithFile(
                individual=candidate.dolphin,
                score=candidate.score,
                photo_id=photos[candidate.row].id,
                side=photos[candidate.row].side,
                original_filename=photos[candidate.row].original_filename,
            )
            for candidate in ranking
        ]


class Catalogue:
    """Les requêtes du catalogue, pour un modèle d'empreintes."""

    def __init__(self, engine: Engine, model: str):
        self.engine = engine
        self.model = model

    def size(self) -> int:
        """Le nombre de photos qui ont une empreinte de ce modèle."""
        with Session(self.engine) as db:
            return db.scalar(
                select(func.count())
                .select_from(Embedding)
                .join(Photo, Embedding.photo_id == Photo.id)
                .where(Embedding.model == self.model, Photo.is_reference)
            )

    def load_references(self) -> References:
        """Les photos des dauphins connus et leurs empreintes.

        ≈ 90 ms pour 2 450 photos : à charger une fois par demande, pas par photo.
        """
        query = (
            select(
                Photo.id,
                Individual.code,
                Photo.side,
                Photo.original_filename,
                Photo.session_id,
                Photo.local_number,
                # En octets : 3 fois plus rapide à lire que le texte de pgvector
                func.vector_send(Embedding.vector, type_=LargeBinary).label("vector"),
            )
            .join(Embedding, Embedding.photo_id == Photo.id)
            .join(Individual, Photo.individual_id == Individual.id)
            .where(Embedding.model == self.model, Photo.is_reference)
            .order_by(Photo.id)
        )
        with Session(self.engine) as db:
            photos = db.execute(query).all()
        return References(photos, read_vectors([photo.vector for photo in photos]))

    def add(
        self,
        code: str,
        side: str,
        original_filename: str,
        sha256: str,
        vector: np.ndarray,
    ) -> CataloguePhoto:
        """Ajoute une photo et son empreinte. `Conflict` si le sha256 existe."""
        with Session(self.engine) as db, db.begin():
            existing = db.scalar(
                select(Photo.id).where(Photo.sha256 == sha256, Photo.is_reference)
            )
            if existing is not None:
                raise Conflict(
                    {"message": "photo déjà au catalogue", "photo_id": existing}
                )
            db.execute(insert(Individual).values(code=code).on_conflict_do_nothing())
            individual = db.scalar(select(Individual.id).where(Individual.code == code))
            photo = Photo(
                is_reference=True,
                delivery=API_DELIVERY,
                original_filename=original_filename,
                individual_id=individual,
                side=side,
                sha256=sha256,
            )
            db.add(photo)
            db.flush()
            db.add(Embedding(photo_id=photo.id, model=self.model, vector=vector))
            return _describe(photo, code)

    def delete(self, photo_id: int) -> bool:
        """Supprime la photo et ses empreintes. Faux si elle n'existe pas."""
        with Session(self.engine) as db, db.begin():
            photo = db.get(Photo, photo_id)
            if photo is None or not photo.is_reference:
                return False
            # Les empreintes partent avec la photo (ON DELETE CASCADE)
            db.delete(photo)
            return True

    def _photos_query(self):
        return (
            select(Photo, Individual.code)
            .join(Embedding, Embedding.photo_id == Photo.id)
            .outerjoin(Individual, Photo.individual_id == Individual.id)
            .where(Embedding.model == self.model, Photo.is_reference)
        )

    def list_all(self, limit: int = 100, offset: int = 0) -> list[CataloguePhoto]:
        query = self._photos_query().order_by(Photo.id).limit(limit).offset(offset)
        with Session(self.engine) as db:
            return [_describe(photo, code) for photo, code in db.execute(query)]

    def get(self, photo_id: int) -> CataloguePhoto | None:
        query = self._photos_query().where(Photo.id == photo_id)
        with Session(self.engine) as db:
            row = db.execute(query).first()
            return None if row is None else _describe(*row)


def read_vectors(vectors: list[bytes]) -> np.ndarray:
    """Le format binaire de pgvector : 4 octets d'en-tête, puis les nombres."""
    numbers = np.frombuffer(b"".join(v[4:] for v in vectors), dtype=">f4")
    dimension = Embedding.vector.type.dim
    return numbers.reshape(len(vectors), dimension).astype(np.float32)
