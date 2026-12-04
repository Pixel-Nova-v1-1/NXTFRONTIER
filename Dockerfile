# Nova Study Single-Container Dockerfile

# Stage 1: Frontend builder
FROM node:22-slim AS frontend-builder
WORKDIR /app/frontend
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci
COPY frontend/ ./
RUN npm run build

# Stage 2: Runtime (FastAPI + SQLite + Next.js Standalone)
FROM python:3.12-slim AS runtime
WORKDIR /app

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    API_HOST=0.0.0.0 \
    API_PORT=5055 \
    INTERNAL_API_URL=http://127.0.0.1:5055 \
    NOVA_STUDY_DATA_DIR=/app/data

RUN apt-get update && apt-get install -y --no-install-recommends \
    supervisor \
    curl \
    && curl -fsSL https://deb.nodesource.com/setup_22.x | bash - \
    && apt-get install -y --no-install-recommends nodejs \
    && rm -rf /var/lib/apt/lists/*

COPY pyproject.toml README.md ./
COPY api/ ./api/
COPY nova_study/ ./nova_study/
COPY services/ ./services/
RUN pip install --no-cache-dir --upgrade pip && pip install --no-cache-dir .

COPY run_api.py ./
COPY scripts/wait-for-api.sh scripts/docker-entrypoint.sh ./scripts/
COPY supervisord.conf /etc/supervisor/conf.d/supervisord.conf

COPY --from=frontend-builder /app/frontend/.next/standalone /app/frontend/
COPY --from=frontend-builder /app/frontend/.next/static /app/frontend/.next/static
COPY --from=frontend-builder /app/frontend/public /app/frontend/public
COPY --from=frontend-builder /app/frontend/start-server.js /app/frontend/start-server.js

RUN mkdir -p /app/data /var/log/supervisor \
    && chmod +x /app/scripts/wait-for-api.sh /app/scripts/docker-entrypoint.sh

EXPOSE 8502 5055

ENTRYPOINT ["/app/scripts/docker-entrypoint.sh"]
CMD ["/usr/bin/supervisord", "-c", "/etc/supervisor/conf.d/supervisord.conf"]
