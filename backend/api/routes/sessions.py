"""Les routes d'une sortie en mer, dans l'ordre où l'appli les appelle.

1. `POST /sessions` : créer la sortie ;
2. `POST /sessions/{id}/photos` : ajouter ses photos, une par une ;
3. `POST /sessions/{id}/match` : proposer des dauphins du catalogue ;
4. `GET /sessions/{id}` : afficher les propositions ;
5. `POST /matches/{id}/decision` : enregistrer le choix humain.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Response, UploadFile

from backend.api.dependencies import (
    MatchesDep,
    ModelDep,
    SessionsDep,
    StorageDep,
    read_photo,
    require_key,
)
from backend.api.errors import NotFound
from backend.api.schemas import (
    AddedPhoto,
    Decision,
    MatchingRequest,
    MatchResult,
    NewSession,
    SessionDetail,
    SessionList,
    Side,
)

router = APIRouter(dependencies=[Depends(require_key)])


@router.get("/sessions")
def list_sessions(sessions: SessionsDep) -> SessionList:
    return SessionList(sessions=sessions.list_all())


@router.post("/sessions", status_code=201)
def create_session(body: NewSession, sessions: SessionsDep) -> SessionDetail:
    session_id = sessions.create(body.date, body.site, body.number, body.created_by)
    return sessions.get(session_id)


@router.get("/sessions/{session_id}")
def get_session(session_id: int, sessions: SessionsDep) -> SessionDetail:
    """La sortie et, pour chaque dauphin : photos, propositions et choix."""
    return sessions.get(session_id)


@router.post("/sessions/{session_id}/photos", status_code=201)
def add_photo(
    session_id: int,
    file: Annotated[UploadFile, File()],
    model: ModelDep,
    sessions: SessionsDep,
    storage: StorageDep,
    local_number: Annotated[int | None, Form(ge=1)] = None,
    side: Annotated[Side | None, Form()] = None,
) -> AddedPhoto:
    """Ajoute une photo best-of : fichier, empreinte et ligne en base.

    Le numéro du dauphin et le côté viennent du nom (`DD_10_…`) s'ils manquent.
    """
    photo = read_photo(file)
    (embedding,) = model.embed([photo.image])
    return sessions.add_photo(
        session_id,
        photo.name,
        photo.sha256,
        embedding,
        write=lambda key: storage.write(key, photo.content),
        local_number=local_number,
        side=side,
    )


@router.post("/sessions/{session_id}/match")
def run_matching(
    session_id: int, body: MatchingRequest, sessions: SessionsDep, matches: MatchesDep
) -> SessionDetail:
    """Propose des dauphins du catalogue pour chaque dauphin de la sortie."""
    matches.run(session_id, body.local_numbers)
    return sessions.get(session_id)


@router.post("/matches/{match_id}/decision")
def save_decision(match_id: int, body: Decision, matches: MatchesDep) -> MatchResult:
    """Le choix humain : dauphin connu, nouveau dauphin ou doute."""
    return matches.decide(match_id, body.decision, body.individual, body.decided_by)


@router.get("/photos/{photo_id}/file", response_class=Response)
def get_photo_file(
    photo_id: int, sessions: SessionsDep, storage: StorageDep
) -> Response:
    """Le fichier d'une photo, du catalogue ou d'une sortie."""
    key = sessions.storage_key_of(photo_id)
    content = storage.read(key)
    if content is None:
        raise NotFound("fichier introuvable")
    return Response(
        content,
        media_type="image/png" if key.lower().endswith(".png") else "image/jpeg",
        # Une photo ne change jamais : le navigateur la garde, pas les proxys
        headers={"Cache-Control": "private, max-age=3600"},
    )
