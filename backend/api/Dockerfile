# L'API Cétolog (FastAPI + CetaceaNet ONNX), sans torch.
# Depuis la racine du dépôt : docker build -f backend/api/Dockerfile .
#
# Variables Clever (console) :
#   CC_DOCKERFILE=backend/api/Dockerfile
#   API_KEY=<clé longue, aléatoire>
#   CORS_ORIGINS=https://<le front>.cleverapps.io
#   DATABASE_URL=<POSTGRESQL_ADDON_URI de l'add-on, extension vector activée>
FROM python:3.13-slim

# Mêmes versions de uv et de Python que la CI
COPY --from=ghcr.io/astral-sh/uv:0.9.7 /uv /bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1 \
    HF_HOME=/app/.hf

COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-install-project --no-default-groups --group api

COPY backend/api/ ./backend/api/
# Les tables et les migrations de la base (cd backend && alembic upgrade head)
COPY backend/models.py backend/alembic.ini ./backend/
COPY backend/alembic/ ./backend/alembic/
ENV PATH="/app/.venv/bin:$PATH"

# Le modèle (209 Mo) est téléchargé et vérifié à la construction :
# au démarrage à froid, rien à télécharger
RUN python -c "from backend.api.modele import telecharger, verifier; verifier(telecharger())"

# Port attendu par Clever Cloud
ENV PORT=8080 ONNX_THREADS=2
EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn backend.api.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
