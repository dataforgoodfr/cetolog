"""L'API de Cétolog : reconnaître un dauphin, gérer le catalogue et les sorties.

Une demande arrive dans `routes/`, qui vérifie ce qui est envoyé et appelle
`services/`, qui lit ou écrit en base. Le modèle vient de `dorsalmatch`.

Les routes du catalogue reprennent celles de CetaMatch (The Dolphin Project,
licence MIT).

Les variables d'environnement sont dans `backend/config.py`.

    API_KEY=cle-locale uv run --group api uvicorn backend.api.main:app --port 8000
    # doc interactive : http://localhost:8000/docs
"""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy.exc import SQLAlchemyError

from backend.api.dependencies import RECIPE
from backend.api.errors import ApiError
from backend.api.routes import catalogue as catalogue_routes
from backend.api.routes import sessions as sessions_routes
from backend.api.schemas import Health
from backend.api.services.catalogue import Catalogue
from backend.api.services.matches import Matches
from backend.api.services.sessions import Sessions
from backend.api.storage import open_storage
from backend.config import Settings
from backend.database.connection import connect
from dorsalmatch import Model


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Prépare ce que les routes utilisent (voir `dependencies.py`)."""
    settings = app.state.settings = Settings()
    settings.expected_key()  # sans clé, l'API ne démarre pas
    if app.state.model is None:  # les tests mettent un faux modèle avant
        app.state.model = Model(
            RECIPE,
            threads=settings.onnx_threads,
        )
    if settings.database_url:
        open_database(app, settings.database_url.get_secret_value())
    if app.state.storage is None:
        app.state.storage = open_storage(settings)
    yield


def open_database(app: FastAPI, url: str) -> None:
    engine = connect(url)
    app.state.catalogue = Catalogue(engine, RECIPE.model)
    app.state.sessions = Sessions(engine, RECIPE.model)
    app.state.matches = Matches(engine, app.state.catalogue, RECIPE.version)


# L'en-tête de `/docs`. Chaque partie se présente elle-même : le `TAG` de ses routes.
DESCRIPTION = """
L'API de Cétolog, l'outil de Miraceti pour le suivi des cétacés en Méditerranée.

Chaque partie du projet a son groupe de routes ci-dessous. Celles qui ont un
cadenas demandent une clé : bouton *Authorize*.
"""

app = FastAPI(
    title="Cétolog API",
    description=DESCRIPTION,
    openapi_tags=[sessions_routes.TAG, catalogue_routes.TAG],
    version="0.2.0",
    lifespan=lifespan,
)
for name in ("settings", "model", "catalogue", "sessions", "matches", "storage"):
    setattr(app.state, name, None)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[o for o in Settings().cors_origins.split(",") if o],
    allow_methods=["GET", "POST", "DELETE"],
    allow_headers=["X-API-Key", "Content-Type"],
)
app.include_router(sessions_routes.router)
app.include_router(catalogue_routes.router)


@app.exception_handler(ApiError)
def error_response(_: Request, error: ApiError) -> JSONResponse:
    return JSONResponse({"detail": error.detail}, status_code=error.code)


@app.get("/health", tags=["État"], summary="Santé de l'API")
def health(request: Request) -> Health:
    """Santé du modèle et de la base. Sans clé, pour la sonde de Clever Cloud."""
    catalogue = request.app.state.catalogue
    database, size = "absente", None
    if catalogue is not None:
        try:
            database, size = "ok", catalogue.size()
        except SQLAlchemyError:  # la base ne répond pas : l'API, elle, tourne
            database = "erreur"
    return Health(
        status="ok",
        model=RECIPE.model,
        dimension=RECIPE.dimension,
        loaded=request.app.state.model is not None,
        database=database,
        catalogue=size,
    )
