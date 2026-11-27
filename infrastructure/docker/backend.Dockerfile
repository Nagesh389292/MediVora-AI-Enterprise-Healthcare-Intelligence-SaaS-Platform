# syntax=docker/dockerfile:1.7
# Multi-stage production image for MediVora AI FastAPI API & Alembic migrations
# Note: .dockerignore excludes tests/docs except docs/ml/model_evaluation_report.json copied explicitly if needed,
# or build stage carries runtime code cleanly with non-root UID 10001.

FROM python:3.13-slim-trixie@sha256:7249d5587b78209a006dc4a3b5340678f84ea729239193aa559962cd8c1fce50 AS builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
    libgomp1 \
    && rm -rf /var/lib/apt/lists/*

COPY backend/requirements.txt /build/requirements.txt
RUN python -m venv /opt/venv \
    && /opt/venv/bin/pip install --upgrade pip \
    && /opt/venv/bin/pip install -r /build/requirements.txt

# -----------------------------------------------------------------------------
FROM python:3.13-slim-trixie@sha256:7249d5587b78209a006dc4a3b5340678f84ea729239193aa559962cd8c1fce50 AS runtime

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH" \
    PYTHONPATH="/app/backend" \
    ML_MODEL_REGISTRY_PATH="/app/ml/registry" \
    WEB_CONCURRENCY="2"

WORKDIR /app

RUN apt-get update && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends \
    libgomp1 \
    libpq5 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 medivora \
    && useradd --uid 10001 --gid medivora --shell /usr/sbin/nologin --create-home medivora

COPY --from=builder /opt/venv /opt/venv
COPY backend/alembic.ini /app/backend/alembic.ini
COPY backend/migrations /app/backend/migrations
COPY backend/app /app/backend/app
COPY ml/preprocessing /app/ml/preprocessing
COPY ml/registry /app/ml/registry
COPY docs/ml/model_evaluation_report.json /app/docs/ml/model_evaluation_report.json
COPY infrastructure/scripts /app/infrastructure/scripts

RUN rm -rf /opt/venv/bin/pip* \
    /opt/venv/lib/python*/site-packages/pip* \
    /opt/venv/lib/python*/site-packages/setuptools* \
    /opt/venv/lib/python*/site-packages/wheel* \
    /usr/local/bin/pip* \
    /usr/local/lib/python*/site-packages/pip* \
    /usr/local/lib/python*/site-packages/setuptools* \
    /usr/local/lib/python*/site-packages/wheel* \
    /usr/local/lib/python3.13/ensurepip \
    && mkdir -p /app/tmp \
    && chown -R medivora:medivora /app

USER 10001:10001

EXPOSE 8000

HEALTHCHECK --interval=15s --timeout=5s --start-period=20s --retries=3 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/health/live', timeout=3)"]

CMD ["sh", "-c", "exec uvicorn app.main:app --app-dir /app/backend --host 0.0.0.0 --port 8000 --workers ${WEB_CONCURRENCY:-2} --timeout-graceful-shutdown 30 --proxy-headers"]
