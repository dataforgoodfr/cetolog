# L'API Cétolog (FastAPI + CetaceaNet ONNX), sans torch.
# Clever Cloud ne déploie que ce fichier. La base n'est pas dedans : c'est l'add-on
# Postgres, donné par DATABASE_URL.
# Depuis la racine du dépôt : docker build -f backend/Dockerfile .
#
# Variables Clever (console) :
#   CC_DOCKERFILE=backend/Dockerfile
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

COPY backend/config.py ./backend/
COPY backend/api/ ./backend/api/
# Les tables et les migrations (cd backend/database && alembic upgrade head)
COPY backend/database/ ./backend/database/
# Le modèle, sans lab/ : la R&D et PyTorch ne vont pas en prod
COPY dorsalmatch/*.py dorsalmatch/recipe.yaml ./dorsalmatch/
ENV PATH="/app/.venv/bin:$PATH"

# Le modèle (209 Mo) est téléchargé et vérifié à la construction :
# au démarrage à froid, rien à télécharger
RUN python -c "import dorsalmatch; dorsalmatch.load()"

# Port attendu par Clever Cloud
ENV PORT=8080 ONNX_THREADS=2
EXPOSE 8080
CMD ["sh", "-c", "exec uvicorn backend.api.main:app --host 0.0.0.0 --port ${PORT:-8080}"]
