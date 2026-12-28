"""Le catalogue en base (Postgres + pgvector) : ajout, lecture, matching.

Les tables `individuals` et `photos` sont celles de `backend/models.py` ;
`embeddings` y ajoute une empreinte par photo et par modèle.

Matching : le meilleur cosinus de chaque dauphin, tous côtés confondus, comme
`demo/propositions.rank`. Recherche exacte, sans index : ≈ 60 ms pour les
2 457 photos du catalogue, ≈ 410 ms pour 100 000. Avant d'ajouter un index,
voir la section « Le catalogue » du README (l'index HNSW testé ratait une
partie du vrai top 10).
"""

from __future__ import annotations

import numpy as np
from sqlalchemy import Engine, func, select
from sqlalchemy.dialects.postgresql import distinct_on, insert
from sqlalchemy.orm import Session

from backend.models import Embedding, Individual, Photo

# Les photos ajoutées par l'API, sans livraison
LIVRAISON_API = "api"


class PhotoEnDouble(Exception):
    """La photo (même sha256) est déjà au catalogue."""

    def __init__(self, photo_id: int):
        super().__init__(f"photo déjà au catalogue : {photo_id}")
        self.photo_id = photo_id


def _ligne(photo: Photo, code: str | None) -> dict:
    return {
        "photo_id": photo.id,
        "individual": code,
        "side": photo.side,
        "original_filename": photo.original_filename,
        "delivery": photo.delivery,
        "sha256": photo.sha256,
    }


class Catalogue:
    """Les requêtes du catalogue, pour un modèle d'empreintes."""

    def __init__(self, engine: Engine, modele: str):
        self.engine = engine
        self.modele = modele

    def taille(self) -> int:
        """Le nombre de photos qui ont une empreinte de ce modèle."""
        with Session(self.engine) as session:
            return session.scalar(
                select(func.count())
                .select_from(Embedding)
                .where(Embedding.model == self.modele)
            )

    def meilleurs_individus(self, vecteur: np.ndarray, top_n: int = 10) -> list[dict]:
        """Les `top_n` dauphins les plus proches, avec leur meilleure photo."""
        distance = Embedding.vector.cosine_distance(vecteur)
        par_individu = (
            select(
                Individual.code.label("individual"),
                (1 - distance).label("score"),
                Photo.id.label("photo_id"),
                Photo.side,
                Photo.original_filename,
            )
            .join(Photo, Embedding.photo_id == Photo.id)
            .join(Individual, Photo.individual_id == Individual.id)
            .where(Embedding.model == self.modele)
            # DISTINCT ON : la photo la plus proche de chaque dauphin
            .ext(distinct_on(Individual.code))
            .order_by(Individual.code, distance)
            .subquery()
        )
        requete = (
            select(par_individu)
            # À score égal, par code : le classement ne change pas d'un appel à l'autre
            .order_by(par_individu.c.score.desc(), par_individu.c.individual)
            .limit(top_n)
        )
        with Session(self.engine) as session:
            return [dict(ligne._mapping) for ligne in session.execute(requete)]

    def ajouter(
        self,
        code: str,
        side: str,
        original_filename: str,
        sha256: str,
        vecteur: np.ndarray,
    ) -> dict:
        """Ajoute une photo et son empreinte. `PhotoEnDouble` si le sha256 existe."""
        with Session(self.engine) as session, session.begin():
            existante = session.scalar(select(Photo.id).where(Photo.sha256 == sha256))
            if existante is not None:
                raise PhotoEnDouble(existante)
            session.execute(
                insert(Individual).values(code=code).on_conflict_do_nothing()
            )
            individu = session.scalar(
                select(Individual.id).where(Individual.code == code)
            )
            photo = Photo(
                delivery=LIVRAISON_API,
                original_filename=original_filename,
                individual_id=individu,
                side=side,
                sha256=sha256,
            )
            session.add(photo)
            session.flush()
            session.add(Embedding(photo_id=photo.id, model=self.modele, vector=vecteur))
            return _ligne(photo, code)

    def supprimer(self, photo_id: int) -> bool:
        """Supprime la photo et ses empreintes. Faux si elle n'existe pas."""
        with Session(self.engine) as session, session.begin():
            photo = session.get(Photo, photo_id)
            if photo is None:
                return False
            # Les empreintes partent avec la photo (ON DELETE CASCADE)
            session.delete(photo)
            return True

    def _requete_photos(self):
        return (
            select(Photo, Individual.code)
            .join(Embedding, Embedding.photo_id == Photo.id)
            .outerjoin(Individual, Photo.individual_id == Individual.id)
            .where(Embedding.model == self.modele)
        )

    def lister(self, limit: int = 100, offset: int = 0) -> list[dict]:
        requete = self._requete_photos().order_by(Photo.id).limit(limit).offset(offset)
        with Session(self.engine) as session:
            return [_ligne(photo, code) for photo, code in session.execute(requete)]

    def obtenir(self, photo_id: int) -> dict | None:
        requete = self._requete_photos().where(Photo.id == photo_id)
        with Session(self.engine) as session:
            ligne = session.execute(requete).first()
            return None if ligne is None else _ligne(*ligne)
