# MedMind deployment image: the API on SQLite plus the built React frontend, one container.
#
# Stage 1 builds the frontend against a same-origin API, so the browser calls /api/v1 on whatever
# host serves the page. No CORS needed, no absolute URL baked into the bundle.
FROM node:20-alpine AS frontend
WORKDIR /web
COPY frontend/package.json frontend/package-lock.json ./
RUN npm ci --no-audit --no-fund
COPY frontend/ ./
ARG VITE_TENANT_ID=clinic-001
ENV VITE_USE_MOCK=false
ENV VITE_API_BASE_URL=
ENV VITE_TENANT_ID=${VITE_TENANT_ID}
ENV VITE_TENANT_HEADER=X-Tenant-ID
RUN npx vite build --outDir /web/dist --emptyOutDir

# Stage 2 runs the API and serves that build.
FROM python:3.11-slim
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1

WORKDIR /app
COPY backend/requirements-render.txt ./
RUN pip install -r requirements-render.txt

COPY backend/ ./
COPY --from=frontend /web/dist ./frontend_dist

# The SQLite file lives beside the app. On a free instance without a disk it is rebuilt and
# re-seeded on every boot, which is fine for a demo.
ENV SQLITE_PATH=/app/medmind.db \
    SEED_DEMO=true \
    APP_ENV=development \
    FRONTEND_DIST=/app/frontend_dist

EXPOSE 8000
CMD ["sh", "-c", "uvicorn server:app --host 0.0.0.0 --port ${PORT:-8000}"]
