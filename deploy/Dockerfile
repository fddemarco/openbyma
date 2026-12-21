# One image for the Cloud Run resources (see infra/gcp): the "openbyma" user app (API + built UI,
# the default command), the "openbyma-admin" app (command app.admin_api.main:app, STATIC_DIR
# /app/frontend/dist/admin) and the "openbyma-weekly" job (deploy/weekly.sh).
# Build from the repository root: docker build -f deploy/Dockerfile .

# Base images are pinned by digest (docs/dependency-policy.md); Dependabot proposes newer ones after a 7-day cooldown.
FROM node:22.23.5-slim@sha256:be979e5523c76fa4d5ca4ebd3099078f220aa47ec39c48ad5b5df9314debd6eb AS web
WORKDIR /app/frontend
RUN corepack enable
COPY frontend/package.json frontend/pnpm-lock.yaml frontend/pnpm-workspace.yaml ./
RUN pnpm install --frozen-lockfile
COPY frontend/ ./
RUN pnpm exec vite build --mode admin && pnpm exec vite build --mode user

FROM python:3.12-slim@sha256:5b5fe805d367f8f5a359ded6ab2652b7f9a206453ee6ee789c0045ba6ec15016
COPY --from=ghcr.io/astral-sh/uv:0.9.30@sha256:538e0b39736e7feae937a65983e49d2ab75e1559d35041f9878b7b7e51de91e4 /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PROJECT_ENVIRONMENT=/app/.venv \
    PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1
WORKDIR /app/backend
COPY backend/pyproject.toml backend/uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY backend/app ./app
COPY backend/scripts ./scripts
COPY transform /app/transform
COPY deploy/weekly.sh deploy/run.sh /app/deploy/
COPY --from=web /app/frontend/dist /app/frontend/dist

# Cloud Run's disk is in memory and starts empty: the warehouse comes from the GCS snapshot.
ENV DATA_DIR=/tmp/openbyma STATIC_DIR=/app/frontend/dist/user HOME=/tmp
RUN useradd --uid 10001 --no-create-home app && chown -R app /app/transform
USER app
EXPOSE 8080
CMD ["uvicorn", "app.user_api.main:app", "--host", "0.0.0.0", "--port", "8080"]
