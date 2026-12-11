# syntax=docker/dockerfile:1
# One image for the API, the Celery worker and Celery beat (same code, different command).
# Tesseract is included so OCR capability reporting is identical in the API and the worker;
# build with --build-arg INSTALL_OCR=false to omit it (OCR then reports OCR_UNAVAILABLE).
FROM python:3.13-slim-bookworm AS base

ARG INSTALL_OCR=true
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    PATH=/opt/venv/bin:$PATH

# psycopg[binary] bundles libpq, so the only system packages are the optional OCR ones.
RUN if [ "$INSTALL_OCR" = "true" ]; then \
      apt-get update \
      && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-ell tesseract-ocr-eng \
      && rm -rf /var/lib/apt/lists/*; \
    fi

# Optional: behind a TLS-intercepting proxy, pass its CA bundle as a build secret (never baked into the image):
#   docker build --secret id=extra_ca,src=/path/to/ca.pem ...
# CA_ENV points pip/uv at the bundle only when the secret is present.
ARG CA_ENV='if [ -s /run/secrets/extra_ca ]; then export PIP_CERT=/run/secrets/extra_ca SSL_CERT_FILE=/run/secrets/extra_ca; fi'
RUN --mount=type=secret,id=extra_ca,required=false sh -c "$CA_ENV; pip install --no-cache-dir uv==0.11.32"

WORKDIR /app
# Dependencies first (cached layer), then the project itself.
COPY pyproject.toml uv.lock README.md ./
RUN --mount=type=secret,id=extra_ca,required=false sh -c "$CA_ENV; uv sync --frozen --no-dev --no-install-project"
COPY packages ./packages
COPY services ./services
COPY apps/api ./apps/api
COPY apps/worker ./apps/worker
COPY migrations ./migrations
COPY alembic.ini ./
# AI-writing model artefacts (only validated ones are used; see ml/README.md). AG_AI_MODEL_DIR=/app/ml/artifacts
COPY ml/artifacts ./ml/artifacts
RUN --mount=type=secret,id=extra_ca,required=false sh -c "$CA_ENV; uv sync --frozen --no-dev --no-editable"

RUN groupadd --system ag && useradd --system --gid ag --home-dir /app --shell /usr/sbin/nologin ag \
 && mkdir -p /data/storage && chown -R ag:ag /data
USER ag

ENV AG_STORAGE_ROOT=/data/storage \
    AG_AI_MODEL_DIR=/app/ml/artifacts
VOLUME ["/data/storage"]
EXPOSE 8000

CMD ["uvicorn", "ag_api.main:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers"]
