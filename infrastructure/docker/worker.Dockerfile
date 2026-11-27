# syntax=docker/dockerfile:1.7
# Dedicated non-root runtime image for MediVora AI Outbox Notification Dispatcher Worker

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
    ML_DRIFT_WORKER_ENABLED="true"

WORKDIR /app

RUN apt-get update && apt-get upgrade -y --no-install-recommends \
    && apt-get install -y --no-install-recommends \
    libgomp1 \
    libpq5 \
    && rm -rf /var/lib/apt/lists/* \
    && groupadd --gid 10001 medivora \
    && useradd --uid 10001 --gid medivora --shell /usr/sbin/nologin --create-home medivora

COPY --from=builder /opt/venv /opt/venv
COPY backend/app /app/backend/app
COPY ml/registry /app/ml/registry

RUN rm -rf /opt/venv/bin/pip* \
    /opt/venv/lib/python*/site-packages/pip* \
    /opt/venv/lib/python*/site-packages/setuptools* \
    /opt/venv/lib/python*/site-packages/wheel* \
    /usr/local/bin/pip* \
    /usr/local/lib/python*/site-packages/pip* \
    /usr/local/lib/python*/site-packages/setuptools* \
    /usr/local/lib/python*/site-packages/wheel* \
    /usr/local/lib/python3.13/ensurepip \
    && mkdir -p /app/mlflow \
    && chown -R medivora:medivora /app

USER 10001:10001

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD ["python", "-c", "import os; os.kill(1, 0)"]

CMD ["python", "-m", "app.workers.notification_runner"]
