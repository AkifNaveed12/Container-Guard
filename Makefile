SHELL := /usr/bin/env bash
.DEFAULT_GOAL := help

COMPOSE_FILE := deploy/compose.yaml
ENV_FILE := deploy/.env

.PHONY: help bootstrap dev test lint contracts scenarios eval deploy check

help:
	@echo "ContainerGuard targets:"
	@echo "  bootstrap  Install deps, start db, run migrations, create admin"
	@echo "  dev        Run api and web in dev mode with reload"
	@echo "  test       Run backend pytest suite"
	@echo "  lint       Run ruff, mypy, eslint, tsc, prettier checks"
	@echo "  contracts  Export OpenAPI JSON and generate TS client in packages/contracts"
	@echo "  scenarios  Run TS-01..TS-12 scenarios on Ubuntu VM (Phase H10/H11)"
	@echo "  eval       Compute evaluation metrics (Phase H11)"
	@echo "  deploy     Build images, compose up, run deploy/check.sh"
	@echo "  check      Run deploy/check.sh security verification"

bootstrap:
	@test -f $(ENV_FILE) || cp deploy/.env.example $(ENV_FILE)
	cd services/api && uv sync --python 3.12
	pnpm install --frozen-lockfile || pnpm install
	docker compose -f $(COMPOSE_FILE) --env-file $(ENV_FILE) up -d db
	docker compose -f $(COMPOSE_FILE) --env-file $(ENV_FILE) run --rm api alembic upgrade head
	docker compose -f $(COMPOSE_FILE) --env-file $(ENV_FILE) run --rm api cg-api bootstrap-admin

dev:
	@echo "Start PostgreSQL via compose and run api + web locally:"
	docker compose -f $(COMPOSE_FILE) --env-file $(ENV_FILE) up -d db
	(cd services/api && uv run uvicorn containerguard.main:app --host 127.0.0.1 --port 8000 --reload) & \
	(pnpm --filter @containerguard/web dev) & \
	wait

test:
	cd services/api && uv run pytest

lint:
	cd services/api && uv run ruff check .
	cd services/api && uv run ruff format --check .
	cd services/api && uv run mypy containerguard
	pnpm --filter @containerguard/web lint
	pnpm --filter @containerguard/web exec tsc --noEmit
	pnpm exec prettier --check "apps/web/src/**/*.{ts,tsx,css}" "packages/contracts/src/**/*.ts"

contracts:
	cd services/api && uv run python -m containerguard.export_openapi ../../packages/contracts/openapi.json
	pnpm --filter @containerguard/contracts generate

scenarios:
	@echo "Scenario scripts are implemented in Phase H10/H11."

eval:
	@echo "Evaluation scripts are implemented in Phase H11."

check:
	bash deploy/check.sh

deploy:
	@test -f $(ENV_FILE) || (echo "Missing deploy/.env (copy from deploy/.env.example)" && exit 1)
	docker compose -f $(COMPOSE_FILE) --env-file $(ENV_FILE) build
	docker compose -f $(COMPOSE_FILE) --env-file $(ENV_FILE) up -d
	bash deploy/check.sh
