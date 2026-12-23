# The whole app in one image: the API serving the built frontend. See docker-compose.yml.
FROM node:22-slim AS frontend
WORKDIR /frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Ubuntu 24.04 like the home server, with its own Python 3.12.
FROM ubuntu:24.04
# WeasyPrint (PDF reports) needs Pango and HarfBuzz; DejaVu has the Polish letters.
RUN apt-get update && apt-get install -y --no-install-recommends \
        ca-certificates python3.12 tzdata \
        libpango-1.0-0 libpangoft2-1.0-0 libharfbuzz-subset0 fonts-dejavu-core \
    && rm -rf /var/lib/apt/lists/*
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv

ENV TZ=Europe/Warsaw \
    UV_PYTHON=/usr/bin/python3.12 \
    UV_PYTHON_DOWNLOADS=never \
    UV_NO_CACHE=1 \
    PATH=/app/backend/.venv/bin:$PATH \
    SKARBONKA_STATIC_DIR=/app/static \
    SKARBONKA_MODELS_DIR=/app/models \
    HF_HOME=/app/models/huggingface

WORKDIR /app/backend
# Dependencies first, so a code change does not download torch again.
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --locked --no-dev --extra embeddings --no-install-project
COPY backend/alembic.ini ./
COPY backend/src ./src
RUN uv sync --locked --no-dev --extra embeddings
COPY --from=frontend /frontend/dist /app/static
# uid 1000 is the usual first user on the host, so mounted folders stay writable.
RUN install -d -o 1000 -g 1000 /app/models /gmail
USER 1000
ENV HOME=/tmp

EXPOSE 8000
CMD ["sh", "-c", "alembic upgrade head && skarbonka seed --if-empty && exec uvicorn skarbonka.api.main:app --host 0.0.0.0 --port 8000"]
