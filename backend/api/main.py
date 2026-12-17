"""L'API de Cétolog : empreintes, matching et catalogue.

Les endpoints reprennent ceux de CetaMatch (The Dolphin Project, licence MIT),
avec notre modèle ONNX (`backend/api/modele.py`) et le catalogue en
Postgres + pgvector (`backend/api/catalogue.py`).

Variables d'environnement :
- `API_KEY` : clé exigée dans l'en-tête `X-API-Key`. Obligatoire : sans elle,
  l'API refuse de démarrer, sauf avec `API_SANS_CLE=1` (en local seulement) ;
- `DATABASE_URL` : la base du catalogue. Sans elle, `/embed` marche, les routes
  du catalogue répondent 503 ;
- `CORS_ORIGINS` : origines autorisées, séparées par des virgules (aucune par défaut) ;
- `MODELE_ONNX`, `MODELE_SHA256`, `ONNX_THREADS` : voir `modele.py`.

    API_KEY=cle-locale uv run --group api uvicorn backend.api.main:app --port 8000
    # doc interactive : http://localhost:8000/docs
"""

from __future__ import annotations

import hashlib
import os
import secrets
from contextlib import asynccontextmanager
from typing import Annotated, Any, Literal

from fastapi import (
    Depends,
    FastAPI,
    File,
    Form,
    HTTPException,
    Query,
    Request,
    UploadFile,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.security import APIKeyHeader
from PIL import Image

from backend.api.modele import DIMENSION, NOM, Modele, lire

# CONSTANTES
MAX_PHOTOS = 20  # par requête : ~30 s sur 2 threads, sous le timeout Clever (~60 s)
MAX_OCTETS = 20 * 1024 * 1024  # par photo
TYPES = {"image/jpeg", "image/png"}


def cle_configuree() -> str | None:
    """La clé attendue ; erreur au démarrage si elle manque sans `API_SANS_CLE=1`."""
    cle = os.environ.get("API_KEY")
    if not cle and os.environ.get("API_SANS_CLE") != "1":
        raise RuntimeError(
            "API_KEY manquante. En local seulement : API_SANS_CLE=1 pour s'en passer."
        )
    return cle


def ouvrir_catalogue(url: str):
    """Le catalogue de la base `url` (import tardif : `/embed` marche sans SQL)."""
    from sqlalchemy import create_engine

    from backend.api.catalogue import Catalogue

    # Certains hébergeurs donnent postgres:// ; SQLAlchemy veut postgresql://
    url = url.replace("postgres://", "postgresql://", 1)
    return Catalogue(create_engine(url, pool_pre_ping=True), NOM)


@asynccontextmanager
async def lifespan(app: FastAPI):
    cle_configuree()
    # Les tests mettent leur propre modèle et leur catalogue avant le démarrage
    if getattr(app.state, "modele", None) is None:
        app.state.modele = Modele()
    if getattr(app.state, "catalogue", None) is None and os.environ.get("DATABASE_URL"):
        app.state.catalogue = ouvrir_catalogue(os.environ["DATABASE_URL"])
    yield


app = FastAPI(
    title="Cétolog API",
    description="Identification des grands dauphins par l'aileron (CetaceaNet, ONNX)",
    version="0.2.0",
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o for o in os.environ.get("CORS_ORIGINS", "").split(",") if o],
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["X-API-Key", "Content-Type"],
)

_en_tete = APIKeyHeader(name="X-API-Key", auto_error=False)


def exiger_cle(cle: str | None = Depends(_en_tete)) -> None:
    attendue = cle_configuree()
    if attendue is None:
        return  # API_SANS_CLE=1 : en local seulement
    # Comparaison à temps constant
    if cle is None or not secrets.compare_digest(cle, attendue):
        raise HTTPException(status_code=401, detail="Clé API absente ou invalide")


def exiger_catalogue(request: Request):
    catalogue = getattr(request.app.state, "catalogue", None)
    if catalogue is None:
        raise HTTPException(status_code=503, detail="Pas de base : DATABASE_URL")
    return catalogue


Cle = Depends(exiger_cle)
Photos = Annotated[list[UploadFile], File()]
# Le catalogue (type non importé ici : `/embed` marche sans SQLAlchemy)
CatalogueDep = Annotated[Any, Depends(exiger_catalogue)]


def lire_photos(files: list[UploadFile]) -> list[tuple[str, str, Image.Image]]:
    """(nom, sha256, image 768 x 768) par fichier ; 413, 415 ou 422 sinon."""
    if len(files) > MAX_PHOTOS:
        raise HTTPException(
            status_code=413, detail=f"{MAX_PHOTOS} photos au plus par requête"
        )
    photos = []
    for fichier in files:
        if fichier.content_type not in TYPES:
            raise HTTPException(
                status_code=415,
                detail=f"{fichier.filename} : JPEG ou PNG seulement",
            )
        contenu = fichier.file.read(MAX_OCTETS + 1)
        if len(contenu) > MAX_OCTETS:
            raise HTTPException(
                status_code=413, detail=f"{fichier.filename} : 20 Mo au plus"
            )
        try:
            image = lire(contenu)
        except Exception as erreur:  # toute photo illisible -> 422
            raise HTTPException(
                status_code=422, detail=f"{fichier.filename} : photo illisible"
            ) from erreur
        photos.append((fichier.filename, hashlib.sha256(contenu).hexdigest(), image))
    return photos


@app.get("/health")
def health(request: Request) -> dict:
    """Santé du modèle et de la base. Sans clé, pour la sonde de Clever Cloud."""
    catalogue = getattr(request.app.state, "catalogue", None)
    base, taille = "absente", None
    if catalogue is not None:
        try:
            base, taille = "ok", catalogue.taille()
        except Exception:  # la base ne répond pas : l'API, elle, tourne
            base = "erreur"
    return {
        "status": "ok",
        "model": NOM,
        "dimension": DIMENSION,
        "loaded": getattr(request.app.state, "modele", None) is not None,
        "database": base,
        "catalogue": taille,
    }


# Les routes sont des `def` et non des `async def` : FastAPI les lance dans un
# thread, le calcul ne bloque pas les autres requêtes


@app.post("/embed", dependencies=[Cle])
def embed(request: Request, files: Photos) -> dict:
    """Des photos (JPEG ou PNG) -> une empreinte de 688 nombres, norme 1."""
    photos = lire_photos(files)
    empreintes = request.app.state.modele.empreintes([p[2] for p in photos])
    return {
        "model": NOM,
        "dimension": DIMENSION,
        "embeddings": [
            {"filename": nom, "embedding": ligne.tolist()}
            for (nom, _, _), ligne in zip(photos, empreintes, strict=True)
        ],
    }


@app.post("/identify", dependencies=[Cle])
def identify(
    request: Request,
    files: Photos,
    catalogue: CatalogueDep,
    top_n: Annotated[int, Query(ge=1, le=50)] = 10,
) -> dict:
    """Des photos -> pour chacune, les `top_n` dauphins du catalogue les plus
    proches : le meilleur cosinus de chaque dauphin et sa photo."""
    photos = lire_photos(files)
    empreintes = request.app.state.modele.empreintes([p[2] for p in photos])
    return {
        "model": NOM,
        "results": [
            {
                "filename": nom,
                "matches": catalogue.meilleurs_individus(ligne, top_n),
            }
            for (nom, _, _), ligne in zip(photos, empreintes, strict=True)
        ],
    }


@app.post("/catalogue", dependencies=[Cle], status_code=201)
def ajouter_au_catalogue(
    request: Request,
    file: Annotated[UploadFile, File()],
    individual: Annotated[str, Form(min_length=1, max_length=64)],
    side: Annotated[Literal["D", "G"], Form()],
    catalogue: CatalogueDep,
) -> dict:
    """Ajoute une photo d'un dauphin connu (code, côté D ou G) au catalogue."""
    from backend.api.catalogue import PhotoEnDouble

    ((nom, sha256, image),) = lire_photos([file])
    (empreinte,) = request.app.state.modele.empreintes([image])
    try:
        return catalogue.ajouter(individual, side, nom, sha256, empreinte)
    except PhotoEnDouble as erreur:
        raise HTTPException(
            status_code=409,
            detail={"message": "photo déjà au catalogue", "photo_id": erreur.photo_id},
        ) from erreur


@app.get("/catalogue", dependencies=[Cle])
def lister_le_catalogue(
    catalogue: CatalogueDep,
    limit: Annotated[int, Query(ge=1, le=500)] = 100,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> dict:
    return {
        "total": catalogue.taille(),
        "photos": catalogue.lister(limit, offset),
    }


@app.get("/catalogue/{photo_id}", dependencies=[Cle])
def lire_une_photo(photo_id: int, catalogue: CatalogueDep) -> dict:
    photo = catalogue.obtenir(photo_id)
    if photo is None:
        raise HTTPException(status_code=404, detail="photo introuvable")
    return photo


@app.delete("/catalogue/{photo_id}", dependencies=[Cle])
def supprimer_une_photo(photo_id: int, catalogue: CatalogueDep) -> dict:
    if not catalogue.supprimer(photo_id):
        raise HTTPException(status_code=404, detail="photo introuvable")
    return {"deleted": photo_id}
