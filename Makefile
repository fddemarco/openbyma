.DEFAULT_GOAL := help
.PHONY: help install hooks precommit dev dev-api dev-web test test-api test-web coverage test-live lint fmt gen-api build clean dbt-build byma-candles daily yahoo cedears-sync seed pull-data push-data indicators trackio infra-check

API_PORT ?= 8000
WEB_PORT ?= 5173
export API_PORT

help: ## Show available targets
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-12s\033[0m %s\n", $$1, $$2}'

install: ## Install backend (uv) and frontend (pnpm) dependencies and the git hooks
	cd backend && uv sync
	cd frontend && pnpm install
	cd frontend && PLAYWRIGHT_BROWSERS_PATH=0 pnpm exec playwright install chromium
	$(MAKE) --no-print-directory hooks

hooks: ## Install the pre-commit / pre-push git hooks
	cd backend && uv run pre-commit install

precommit: ## Run every pre-commit hook on all files
	cd backend && uv run pre-commit run --all-files

dev: ## Run API and UI together (Ctrl+C stops both)
	@$(MAKE) -j2 --no-print-directory dev-api dev-web

dev-api: ## Run the FastAPI server with reload
	cd backend && uv run uvicorn app.main:app --reload --port $(API_PORT)

dev-web: ## Run the Vite dev server (proxies /api to the API)
	cd frontend && pnpm dev --port $(WEB_PORT)

test: test-api test-web ## Run all tests

test-api: ## Backend tests, in parallel (one worker per CPU)
	cd backend && uv run pytest -n auto

test-web:
	cd frontend && pnpm test

coverage: ## Run both test suites with coverage reports
	cd backend && uv run pytest -n auto --cov --cov-report=term --cov-report=xml
	cd frontend && pnpm test:coverage

test-live: ## Smoke-test the live BYMA API (network)
	cd backend && uv run pytest -m live

lint: ## Lint + typecheck everything (ruff, pyrefly, vue-tsc, prettier)
	cd backend && uv run ruff check . && uv run ruff format --check .
	cd backend && uv run pyrefly check
	cd frontend && pnpm lint

fmt: ## Format everything
	cd backend && uv run ruff check --fix . && uv run ruff format .
	cd frontend && pnpm format

gen-api: ## Regenerate the typed frontend API client from FastAPI's OpenAPI schema
	cd backend && uv run python -m scripts.export_openapi
	cd frontend && pnpm gen-api

build: ## Production build of the frontend
	cd frontend && pnpm build

dbt-build: ## Run dbt build directly (stop `make dev-api` first: DuckDB is single-writer)
	cd backend && uv run dbt build --project-dir ../transform --profiles-dir ../transform

byma-candles: ## Load BYMA candles (stop dev-api first), e.g. ARGS="--symbols GGAL --resolution D,5"
	cd backend && uv run python -m scripts.load_byma candles $(ARGS)

daily: ## The daily chain: BYMA candles, dbt build, indicators (stop dev-api first; skips non-trading days)
	cd backend && uv run python -m scripts.load_byma daily $(ARGS)

yahoo: ## Load Yahoo US candles, fundamentals and earnings (stop dev-api first), e.g. ARGS="--top 100"
	cd backend && uv run python -m scripts.load_byma yahoo $(ARGS)

seed: ## Create the default pipelines that are missing (byma-candles, yahoo-market, indicators)
	cd backend && uv run python -m scripts.load_byma seed

pull-data: ## Replace the local warehouse with the Hugging Face snapshot (stop dev-api first)
	cd backend && uv run python -m scripts.sync_data pull

push-data: ## Publish the local warehouse to the Hugging Face snapshot (stop dev-api first)
	cd backend && uv run python -m scripts.sync_data push

cedears-sync: ## Map CEDEARs to US tickers and infer ratios (stop dev-api first)
	cd backend && uv run python -m scripts.load_byma cedears-sync

indicators: ## Rebuild analytics.indicators from the dbt marts (stop dev-api first; run dbt-build before)
	cd backend && uv run python -m scripts.load_byma indicators $(ARGS)

trackio: ## Serve the trackio dashboard of portfolio experiments (http://localhost:7860)
	cd backend && TRACKIO_DIR=../data/trackio GRADIO_SERVER_PORT=7860 uv run trackio show --project openbyma-portfolio $(ARGS)

clean: ## Delete local data (SQLite, DuckDB, dlt state)
	rm -rf data

infra-check: ## Terraform fmt, validate and offline plan tests for infra/gcp (needs terraform >= 1.9)
	cd infra/gcp && terraform fmt -check -recursive && terraform init -backend=false -lockfile=readonly >/dev/null && terraform validate && terraform test
