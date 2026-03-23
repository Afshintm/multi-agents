# Multi-stage Dockerfile for HR Data Transformation & Validation System
# Uses Poetry for dependency management and LangGraph server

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

WORKDIR /app/services/worker
RUN mkdir -p /app/services/worker/downloaded

COPY services/worker/pyproject.toml services/worker/poetry.lock* /app/services/worker/
COPY packages/ /app/packages

WORKDIR /app/services/worker
RUN poetry install --no-root && rm -rf $POETRY_CACHE_DIR

# ─────────────────────────────────────────────────────────────────────────────
FROM python:3.12-slim AS runtime

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PATH="/app/.venv/bin:$PATH" \
    PYTHONPATH="/app/src:/app/packages"

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    libreoffice-writer \
    && apt-get upgrade -y --no-install-recommends libc6 libc-bin \
    && rm -rf /var/lib/apt/lists/*

RUN useradd -m -u 1000 appuser && \
    mkdir -p /app /app/data /app/output /app/logs && \
    chown -R appuser:appuser /app

WORKDIR /app

COPY --from=builder --chown=appuser:appuser /app/services/worker/.venv /app/.venv
COPY --chown=appuser:appuser services/worker/src ./src
COPY --chown=appuser:appuser packages/common /app/packages/common

RUN mkdir -p /app/logs && chown -R appuser:appuser /app

USER appuser

HEALTHCHECK --interval=30s --timeout=10s --start-period=5s --retries=3 \
    CMD python -c "import sys; sys.exit(0)" || exit 1

ENTRYPOINT ["python", "src/sqs_worker.py"]
CMD []
