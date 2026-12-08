# One image for both Cloud Run resources (see infra/gcp): the "openbyma" service (API + built
# UI, the default command) and the "openbyma-weekly" job (deploy/weekly.sh).
# Build from the repository root: docker build -f deploy/Dockerfile .

FROM node:22-slim AS web
WORKDIR /app/frontend
RUN corepack enable
COPY frontend/package.json frontend/pnpm-lock.yaml frontend/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend/ ./
RUN pnpm exec vite build

FROM python:3.12-slim
COPY --from=ghcr.io/astral-sh/uv:0.9 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/app ./app
COPY backend/scripts ./scripts
COPY transform /app/transform
COPY deploy/weekly.sh /app/deploy/weekly.sh
COPY --from=web /app/frontend/dist /app/frontend/dist

# Cloud Run's disk is in memory and starts empty: the warehouse comes from the GCS snapshot.
ENV DATA_DIR=/tmp/openbyma STATIC_DIR=/app/frontend/dist HOME=/tmp
RUN useradd --uid 10001 --no-create-home app && chown -R app /app/transform
USER app
EXPOSE 8080
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8080"]
