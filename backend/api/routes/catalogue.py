"""Les routes du catalogue : identification, ajout et lecture.

Les routes sont des `def` et non des `async def` : FastAPI les lance chacune dans un
thread, et un calcul long ne bloque pas les autres requêtes.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile

from backend.api.dependencies import (
    RECIPE,
    CatalogueDep,
    ModelDep,
    read_photo,
    read_photos,
    require_key,
)
from backend.api.errors import NotFound
from backend.api.schemas import (
    CataloguePage,
    CataloguePhoto,
    DeletedPhoto,
    Identification,
    IdentifiedPhoto,
    Side,
)

router = APIRouter(dependencies=[Depends(require_key)])


@router.post("/identify")
def identify(
    files: Annotated[list[UploadFile], File()],
    model: ModelDep,
    catalogue: CatalogueDep,
    top_n: Annotated[int, Query(ge=1, le=50)] = RECIPE.top,
) -> Identification:
    """Des photos -> pour chacune, les `top_n` dauphins du catalogue les plus
    proches : le meilleur cosinus de chaque dauphin et sa photo."""
    photos = read_photos(files)
    embeddings = model.embed([photo.image for photo in photos])
    references = catalogue.load_references()
    return Identification(
        model=RECIPE.model,
        results=[
            IdentifiedPhoto(
                filename=photo.name,
                matches=references.closest(embedding[None], top_n),
            )
            for photo, embedding in zip(photos, embeddings, strict=True)
        ],
    )


@router.post("/catalogue", status_code=201)
def add_to_catalogue(
    file: Annotated[UploadFile, File()],
    individual: Annotated[str, Form(min_length=1, max_length=64)],
    side: Annotated[Side, Form()],
    model: ModelDep,
    catalogue: CatalogueDep,
) -> CataloguePhoto:
    """Ajoute une photo d'un dauphin connu (code, côté D ou G) au catalogue."""
    photo = read_photo(file)
    (embedding,) = model.embed([photo.image])
    return catalogue.add(individual, side, photo.name, photo.sha256, embedding)


@router.get("/catalogue")
def list_catalogue(
    catalogue: CatalogueDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> CataloguePage:
    return CataloguePage(
        total=catalogue.size(), photos=catalogue.list_all(limit, offset)
    )


@router.get("/catalogue/{photo_id}")
def get_photo(photo_id: int, catalogue: CatalogueDep) -> CataloguePhoto:
    photo = catalogue.get(photo_id)
    if photo is None:
        raise NotFound("photo introuvable")
    return photo


@router.delete("/catalogue/{photo_id}")
def delete_photo(photo_id: int, catalogue: CatalogueDep) -> DeletedPhoto:
    if not catalogue.delete(photo_id):
        raise NotFound("photo introuvable")
    return DeletedPhoto(deleted=photo_id)
