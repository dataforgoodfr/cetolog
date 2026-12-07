# Depuis la racine : docker build -f ml/Dockerfile .
# Clever app cetolog-ml : CC_DOCKERFILE=ml/Dockerfile
#
# Variables Clever (console) :
#   MODEL_URI=models:/cetolog-embedder@production
#   MLFLOW_TRACKING_URI=https://app-….cleverapps.io
#   MLFLOW_TRACKING_USERNAME / MLFLOW_TRACKING_PASSWORD
#     si le tracking a CC_HTTP_BASIC_AUTH
#   HF_HOME optionnel (défaut /tmp/huggingface)
FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.9.7 /uv /bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1

# OpenMP pour les wheels PyTorch CPU
RUN apt-get update \
    && apt-get install -y --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml uv.lock ./
# Cache BuildKit : un lockfile modifié ne retélécharge pas les wheels déjà vues.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-install-project --no-default-groups --group ml

# Port attendu par Clever Cloud (HTTP sur 8080).
# --env-manager local : le venv image porte déjà le groupe ml.
ENV PATH="/app/.venv/bin:$PATH" \
    MODEL_URI="models:/cetolog-embedder@production" \
    HF_HOME=/tmp/huggingface \
    PORT=8080
EXPOSE 8080

CMD ["sh", "-c", "exec mlflow models serve -m \"$MODEL_URI\" -h 0.0.0.0 -p \"${PORT:-8080}\" --env-manager local"]
