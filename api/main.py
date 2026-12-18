from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request, UploadFile
from PIL import Image

import dorsalmatch

# CONSTANTES
MODEL = "cetaceanet"
MAX_BYTES = 20 * 1024 * 1024


# Le modèle est chargé une fois, au démarrage
@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.embedder = dorsalmatch.Embedder(MODEL)
    yield


app = FastAPI(title="Cétolog ML", lifespan=lifespan)


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "model": MODEL}


# def et non async def : le calcul tourne dans un thread et ne bloque pas /health
@app.post("/embed")
def embed(request: Request, file: UploadFile) -> dict:
    if file.size > MAX_BYTES:
        raise HTTPException(413, f"Photo trop lourde : {MAX_BYTES} octets au plus")
    try:
        # Sans rotation EXIF, comme les empreintes du catalogue
        image = Image.open(file.file)
        image.load()
    except (OSError, SyntaxError, ValueError, Image.DecompressionBombError) as error:
        raise HTTPException(400, "Photo illisible") from error

    embedding = request.app.state.embedder.embed([image])[0]
    return {
        "model": MODEL,
        "dimension": len(embedding),
        "embedding": embedding.tolist(),
    }
