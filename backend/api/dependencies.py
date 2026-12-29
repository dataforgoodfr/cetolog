"""Ce dont les routes ont besoin : la clé, le modèle, la base, les photos reçues.

FastAPI fournit chaque valeur à la route qui la demande en paramètre :

    def my_route(catalogue: CatalogueDep, model: ModelDep): ...
"""

from __future__ import annotations

import hashlib
import io
import secrets
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Request, UploadFile
from fastapi.security import APIKeyHeader
from PIL import Image

from backend.api.errors import (
    InvalidKey,
    InvalidRequest,
    TooLarge,
    Unavailable,
    WrongFormat,
)
from backend.api.services.catalogue import Catalogue
from backend.api.services.matches import Matches
from backend.api.services.sessions import Sessions
from backend.api.storage import Storage
from dorsalmatch import Model, load_recipe

RECIPE = load_recipe()
MAX_PHOTOS = 20  # par requête : ~30 s sur 2 threads, sous le timeout Clever (~60 s)
MAX_BYTES = 20 * 1024 * 1024  # par photo
TYPES = {"image/jpeg", "image/png"}


# La clé d'API


def require_key(
    request: Request,
    key: str | None = Depends(APIKeyHeader(name="X-API-Key", auto_error=False)),
) -> None:
    expected = request.app.state.settings.expected_key()
    if expected is None:
        return
    # compare_digest : le temps de réponse ne renseigne pas sur la clé
    if key is None or not secrets.compare_digest(key, expected):
        raise InvalidKey("Clé API absente ou invalide")


# Ce que `main.py` prépare au démarrage, dans `app.state`


def model(request: Request) -> Model:
    return request.app.state.model


def catalogue(request: Request) -> Catalogue:
    return _require(request.app.state.catalogue, "Pas de base : DATABASE_URL")


def sessions(request: Request) -> Sessions:
    return _require(request.app.state.sessions, "Pas de base : DATABASE_URL")


def matches(request: Request) -> Matches:
    return _require(request.app.state.matches, "Pas de base : DATABASE_URL")


def storage(request: Request) -> Storage:
    return _require(request.app.state.storage, "Pas de photos : PHOTOS_BUCKET")


def _require(value, message: str):
    if value is None:
        raise Unavailable(message)
    return value


ModelDep = Annotated[Model, Depends(model)]
CatalogueDep = Annotated[Catalogue, Depends(catalogue)]
SessionsDep = Annotated[Sessions, Depends(sessions)]
MatchesDep = Annotated[Matches, Depends(matches)]
StorageDep = Annotated[Storage, Depends(storage)]


# Les photos reçues


@dataclass(frozen=True)
class ReceivedPhoto:
    name: str
    content: bytes
    sha256: str
    image: Image.Image


def read_photos(files: list[UploadFile]) -> list[ReceivedPhoto]:
    """Les photos envoyées, vérifiées."""
    if len(files) > MAX_PHOTOS:
        raise TooLarge(f"{MAX_PHOTOS} photos au plus par requête")
    return [read_photo(file) for file in files]


def read_photo(file: UploadFile) -> ReceivedPhoto:
    if file.content_type not in TYPES:
        raise WrongFormat(f"{file.filename} : JPEG ou PNG seulement")
    content = file.file.read(MAX_BYTES + 1)
    if len(content) > MAX_BYTES:
        raise TooLarge(f"{file.filename} : 20 Mo au plus")
    try:
        # Réduite tout de suite à la taille du modèle : 20 photos en pleine
        # résolution rempliraient la mémoire
        size = (RECIPE.image_size, RECIPE.image_size)
        image = Image.open(io.BytesIO(content)).convert("RGB")
        image = image.resize(size, Image.Resampling.BICUBIC)
    except Exception as error:  # Pillow a de nombreuses erreurs différentes
        raise InvalidRequest(f"{file.filename} : photo illisible") from error
    return ReceivedPhoto(
        name=file.filename,
        content=content,
        sha256=hashlib.sha256(content).hexdigest(),
        image=image,
    )
