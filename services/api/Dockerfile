# Dockerfile for abcd Form Generator API (FastAPI)
# Build from project root: docker build -t abcd-api -f services/api/Dockerfile .

FROM python:3.12-slim AS builder

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    POETRY_VERSION=2.2.1 \
    POETRY_HOME="/opt/poetry" \
    POETRY_NO_INTERACTION=1 \
    POETRY_VIRTUALENVS_IN_PROJECT=true \
    POETRY_VIRTUALENVS_CREATE=true \
    POETRY_CACHE_DIR=/tmp/poetry_cache

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    build-essential \
    && rm -rf /var/lib/apt/lists/*

RUN curl -sSL https://install.python-poetry.org | python3 - && \
    ln -s /opt/poetry/bin/poetry /usr/local/bin/poetry

WORKDIR /app

COPY packages /app/packages
COPY services/api/pyproject.toml services/api/poetry.lock* /app/services/api/

WORKDIR /app/services/api
RUN poetry install --no-root && rm -rf $POETRY_CACHE_DIR

# ─────────────────────────────────────────────────────────────────────────────
FROM python:3.12-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/services/api/.venv/bin:$PATH" \
    PYTHONPATH=/app/services/api:/app/packages:/app/services/worker/src

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    libreoffice-writer \
    && apt-get upgrade -y --no-install-recommends libc6 libc-bin \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 1000 appuser && mkdir -p /app /app/downloaded && chown -R appuser:appuser /app

WORKDIR /app

COPY --from=builder --chown=appuser:appuser /app/services/api/.venv /app/services/api/.venv
COPY --chown=appuser:appuser packages /app/packages
COPY --chown=appuser:appuser services/api/src /app/services/api/src
# Worker source needed for direct mode (POST /generate runs pipeline in-process)
COPY --chown=appuser:appuser services/worker/src /app/services/worker/src

USER appuser
WORKDIR /app/services/api

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=10s --start-period=10s --retries=3 \
    CMD curl --fail http://localhost:8000/health || exit 1

ENTRYPOINT ["uvicorn", "src.fast_backend:app", "--host", "0.0.0.0", "--port", "8000"]
CMD []
