"""Les sorties en mer et leurs photos.

Dans une sortie, chaque dauphin a un numéro local (1, 2, 3…), en attendant de savoir
qui il est. Le matching et le choix humain sont dans `matches.py`.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Callable
from datetime import date as Date
from pathlib import PurePosixPath

import numpy as np
from sqlalchemy import Engine, func, select
from sqlalchemy.dialects.postgresql import distinct_on
from sqlalchemy.orm import Session

from backend.api.errors import Conflict, InvalidRequest, NotFound
from backend.api.schemas import (
    AddedPhoto,
    MatchResult,
    SessionDetail,
    SessionDolphin,
    SessionInfo,
    SessionPhoto,
    SessionSummary,
)
from backend.database.models import Embedding, Individual, Match, MatchingSession, Photo

# DD_10_20230307_1_Sete_….jpg : côté droit, dauphin n° 10
BEST_OF_NAME = re.compile(r"^D([DG])_(\d+)_")


class Sessions:
    """Les requêtes des sorties. `model` : le nom écrit avec chaque empreinte."""

    def __init__(self, engine: Engine, model: str):
        self.engine = engine
        self.model = model

    def create(
        self, day: Date, site: str, number: int | None, created_by: str | None
    ) -> int:
        """Crée une sortie et rend son id. Sans numéro : le suivant de ce jour-là."""
        with Session(self.engine) as db, db.begin():
            # Un seul créateur de sortie à la fois : pas de numéro en double
            db.execute(select(func.pg_advisory_xact_lock(1)))
            numbers = db.scalars(
                select(MatchingSession.number).where(MatchingSession.date == day)
            ).all()
            if number is None:
                number = max(numbers, default=0) + 1
            if number in numbers:
                raise Conflict(f"la sortie n° {number} du {day} existe déjà")

            session = MatchingSession(
                name=session_name(day, number, site),
                date=day,
                number=number,
                site=site,
                created_by=created_by,
            )
            db.add(session)
            db.flush()  # donne l'id
            return session.id

    def list_all(self) -> list[SessionSummary]:
        """Les sorties, de la plus récente à la plus ancienne, avec l'avancement."""
        photos = (
            select(
                Photo.session_id,
                func.count().label("photos"),
                func.count(Photo.local_number.distinct()).label("individuals"),
            )
            .group_by(Photo.session_id)
            .subquery()
        )
        latest = latest_matches().subquery()
        decisions = (
            select(latest.c.session_id, func.count().label("decided"))
            .where(latest.c.decision.is_not(None))
            .group_by(latest.c.session_id)
            .subquery()
        )
        query = (
            select(
                MatchingSession,
                func.coalesce(photos.c.photos, 0),
                func.coalesce(photos.c.individuals, 0),
                func.coalesce(decisions.c.decided, 0),
            )
            .outerjoin(photos, photos.c.session_id == MatchingSession.id)
            .outerjoin(decisions, decisions.c.session_id == MatchingSession.id)
            .order_by(MatchingSession.date.desc(), MatchingSession.number.desc())
        )
        with Session(self.engine) as db:
            rows = db.execute(query)
            return [
                SessionSummary(
                    **session_fields(session),
                    photos=photo_count,
                    individuals=dolphin_count,
                    decided=decision_count,
                )
                for session, photo_count, dolphin_count, decision_count in rows
            ]

    def get(self, session_id: int) -> SessionDetail:
        """La sortie et ses dauphins : photos, propositions et choix de chacun."""
        with Session(self.engine) as db:
            session = db.get(MatchingSession, session_id)
            if session is None:
                raise NotFound("sortie introuvable")

            dolphins: dict[int, SessionDolphin] = {}
            photos = db.scalars(
                select(Photo)
                .where(Photo.session_id == session_id)
                .order_by(Photo.local_number, Photo.side, Photo.id)
            )
            for photo in photos:
                if photo.local_number not in dolphins:
                    dolphins[photo.local_number] = SessionDolphin(
                        local_number=photo.local_number,
                        status="to_match",
                        photos=[],
                        match=None,
                    )
                dolphins[photo.local_number].photos.append(
                    SessionPhoto(
                        photo_id=photo.id,
                        side=photo.side,
                        original_filename=photo.original_filename,
                    )
                )

            matches = db.scalars(latest_matches().where(Match.session_id == session_id))
            for match in matches:
                dolphin = dolphins.get(match.local_number)
                if dolphin is None:  # ses photos ont été supprimées du catalogue
                    continue
                dolphin.status = "to_review" if match.decision is None else "decided"
                dolphin.match = describe_match(db, match)

            return SessionDetail(
                **session_fields(session), individuals=list(dolphins.values())
            )

    def add_photo(
        self,
        session_id: int,
        name: str,
        sha256: str,
        embedding: np.ndarray,
        write: Callable[[str], None],
        local_number: int | None = None,
        side: str | None = None,
    ) -> AddedPhoto:
        """Ajoute une photo à la sortie : fichier, ligne et empreinte ensemble.

        Le numéro et le côté manquants viennent du nom (`DD_10_…`). Toujours sans
        numéro, la photo ouvre un nouveau dauphin. `write(key)` range le fichier.
        """
        name = safe_filename(name)
        if parsed := BEST_OF_NAME.match(name):
            side = side or parsed[1]
            local_number = local_number or int(parsed[2])

        with Session(self.engine) as db, db.begin():
            session = lock_session(db, session_id)
            if local_number is None:
                last = db.scalar(
                    select(func.max(Photo.local_number)).where(
                        Photo.session_id == session_id
                    )
                )
                local_number = (last or 0) + 1

            key = f"best_of/{session.name}/{name}"
            existing = db.scalar(
                select(Photo.id).where(
                    Photo.session_id == session_id,
                    (Photo.sha256 == sha256) | (Photo.storage_key == key),
                )
            )
            if existing is not None:
                raise Conflict(f"{name} : photo déjà dans cette sortie")

            photo = Photo(
                storage_key=key,
                is_reference=False,
                session_id=session_id,
                local_number=local_number,
                delivery=session.name,
                original_filename=name,
                side=side,
                date=session.date,
                site=session.site,
                sha256=sha256,
            )
            db.add(photo)
            db.flush()  # donne l'id
            db.add(Embedding(photo_id=photo.id, model=self.model, vector=embedding))
            db.flush()
            # En dernier : si le fichier ne s'écrit pas, rien ne reste en base
            write(key)
            return AddedPhoto(
                photo_id=photo.id,
                local_number=local_number,
                side=side,
                storage_key=key,
            )

    def storage_key_of(self, photo_id: int) -> str:
        """Le chemin du fichier dans le stockage."""
        with Session(self.engine) as db:
            key = db.scalar(select(Photo.storage_key).where(Photo.id == photo_id))
        if key is None:
            raise NotFound("photo introuvable")
        return key


# Les noms


def session_name(day: Date, number: int, site: str) -> str:
    """2023-03-07, 1, « Sète » -> best_of_20230307_1_Sete"""
    # NFKD sépare une lettre de son accent ; re.sub ne garde que la lettre
    clean = re.sub(r"[^A-Za-z0-9]", "", unicodedata.normalize("NFKD", site))
    if not clean:
        raise InvalidRequest("site : au moins une lettre ou un chiffre")
    return f"best_of_{day:%Y%m%d}_{number}_{clean}"


def safe_filename(name: str) -> str:
    """Le nom seul, sans dossier ni caractère gênant dans un chemin."""
    clean = re.sub(r"[^\w.\-]", "_", PurePosixPath(name.replace("\\", "/")).name)
    if not clean.strip("._"):
        raise InvalidRequest(f"nom de fichier invalide : {name!r}")
    return clean


# Partagé avec `matches.py`


def lock_session(db: Session, session_id: int) -> MatchingSession:
    """La sortie, réservée jusqu'à la fin de la transaction."""
    session = db.scalar(
        select(MatchingSession)
        .where(MatchingSession.id == session_id)
        .with_for_update()
    )
    if session is None:
        raise NotFound("sortie introuvable")
    return session


def latest_matches():
    """Le match le plus récent de chaque dauphin de chaque sortie : lui seul compte."""
    return (
        select(Match)
        .ext(distinct_on(Match.session_id, Match.local_number))
        .order_by(Match.session_id, Match.local_number, Match.id.desc())
    )


def session_fields(session: MatchingSession) -> dict:
    """Ce que la liste des sorties et le détail d'une sortie ont en commun."""
    return {field: getattr(session, field) for field in SessionInfo.model_fields}


def describe_match(db: Session, match: Match) -> MatchResult:
    code = None
    if match.individual_id is not None:
        code = db.get(Individual, match.individual_id).code

    # Le rang du dauphin choisi ; vide s'il n'était pas proposé
    proposed = [candidate["individual"] for candidate in match.candidates]
    rank = proposed.index(code) + 1 if code in proposed else None
    return MatchResult(
        id=match.id,
        model=match.model,
        recipe_version=match.recipe_version,
        candidates=match.candidates,
        decision=match.decision,
        individual=code,
        rank=rank,
        decided_by=match.decided_by,
        decided_at=match.decided_at,
    )
