# syntax-free on purpose: builds offline, without fetching a Dockerfile frontend
ARG REGISTRY=docker.io
FROM ${REGISTRY}/library/node:22-slim AS ui
WORKDIR /ui
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
# The app shows the user guide
COPY docs/user-guide.md /docs/user-guide.md
RUN npm run build

FROM ${REGISTRY}/library/python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin privai \
 && mkdir /data /var/lib/privai-vault && chown privai /data /var/lib/privai-vault && chmod 700 /data /var/lib/privai-vault
WORKDIR /srv/backend
COPY backend/constraints.txt backend/requirements.txt backend/requirements-vault.txt ./

# The vault carries only what it needs: no parsers, no models, no AI clients
FROM base AS vault
RUN pip install -r requirements-vault.txt -c constraints.txt
COPY backend/app/__init__.py app/__init__.py
COPY backend/app/core app/core
COPY backend/app/vault app/vault
USER privai
EXPOSE 8201
CMD ["uvicorn", "app.vault.server:create_app", "--factory", "--host", "0.0.0.0", "--port", "8201", "--no-access-log", "--no-server-header"]

# API, workers and AI gateway
FROM base AS app
RUN pip install -r requirements.txt -c constraints.txt
# Reading scanned images needs Tesseract. Build with WITH_OCR=0 to leave it out.
ARG WITH_OCR=1
RUN if [ "$WITH_OCR" = 1 ]; then apt-get update && apt-get install -y --no-install-recommends tesseract-ocr tesseract-ocr-ara && rm -rf /var/lib/apt/lists/*; fi
COPY backend/app app
COPY ml/registry /srv/ml/registry
COPY --from=ui /ui/dist /srv/frontend/dist
USER privai
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080", "--no-access-log", "--no-server-header", "--proxy-headers", "--forwarded-allow-ips", "*"]
