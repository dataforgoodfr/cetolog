# Depuis la racine : docker build -f api/Dockerfile .
FROM python:3.13-slim

COPY --from=ghcr.io/astral-sh/uv:0.9.7 /uv /bin/uv

WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy PYTHONUNBUFFERED=1

# Versions de uv.lock, mais torch en version CPU : uv sync installerait 3 Go de CUDA
COPY pyproject.toml uv.lock ./
RUN uv export --frozen --no-default-groups --group api --group ml \
        --no-emit-project --no-hashes --output-file /tmp/versions.txt \
    && uv venv \
    && uv pip install --torch-backend cpu --group api --group ml \
        --constraints /tmp/versions.txt

COPY dorsalmatch/ dorsalmatch/
COPY api/ api/

# Poids des modèles : à garder dans un volume
ENV PATH="/app/.venv/bin:$PATH" \
    HF_HOME=/cache/huggingface
EXPOSE 8000

CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
