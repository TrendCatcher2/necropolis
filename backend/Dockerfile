# Necropolis app: FastAPI serves the API and the graveyard page. Build context: backend/
FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv
WORKDIR /app
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY necropolis ./necropolis
RUN useradd -m app && mkdir -p /app/data && chown app /app/data
USER app
ENV NECROPOLIS_DB_PATH=/app/data/necropolis.db NECROPOLIS_PROBES_DISABLED=1 PYTHONUNBUFFERED=1
EXPOSE 8000
CMD ["sh", "-c", "exec uv run --no-sync uvicorn --factory necropolis.api:create_app --host 0.0.0.0 --port ${PORT:-8000}"]
