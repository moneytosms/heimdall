# Interfaces are deliberately fail-closed until the owning worker implements them.
.PHONY: help scaffold-check setup doctor up dev migrate seed smoke logs down test test-api test-sdk test-web test-skill test-e2e lint format typecheck benchmark benchmark-skill demo
.DEFAULT_GOAL := help

help:
	@printf '%s\n' \
	  'make setup             Check tools, create private local config, install dependencies' \
	  'HEIMDALL_CONFIG_MODE=process make up  Use exported config; skip .env loading' \
	  'make doctor            Check tools, ports, stack health and Flagsmith warehouse' \
	  'make up                Build and start the complete stack; preserve volumes' \
	  'make dev               Start hot-reload stack; preserve volumes' \
	  'make migrate           Apply Heimdall database migrations' \
	  'make seed              Create or reuse authorized demo fixtures' \
	  'make smoke             Read-only stack, warehouse and SDK resolution check' \
	  'make logs SERVICE=api  Follow logs for a service or the full stack' \
	  'make down              Stop containers; preserve volumes' \
	  'make test              Run deterministic backend, SDK, experiment, web and skill tests' \
	  'make test-api|test-sdk|test-web|test-skill' \
	  'make test-e2e          Run on opted-in disposable stack only' \
	  'make lint|format|typecheck' \
	  'make benchmark MODE=offline LIMIT=5 EXPERIMENT_ID=<id> IDEMPOTENCY_KEY=<optional-stable-key>' \
	  'make benchmark-skill EVIDENCE=<path>' \
	  'make demo              Check demo prerequisites and print demo flow' \
	  'make scaffold-check    Validate scaffold contracts'

scaffold-check:
	@python3 scripts/check-scaffold.py

setup:
	@bash scripts/setup.sh

doctor:
	@bash scripts/doctor.sh

up:
	@bash scripts/up.sh

dev:
	@bash scripts/dev.sh

migrate:
	@bash scripts/migrate.sh

seed:
	@bash scripts/seed.sh

smoke:
	@bash scripts/smoke.sh

logs:
	@SERVICE='$(SERVICE)' bash scripts/logs.sh

down:
	@bash scripts/down.sh

test:
	@bash scripts/test.sh

test-api:
	@cd backend && uv run --locked pytest

test-sdk:
	@uv run --locked --project packages/sdk pytest packages/sdk/tests

test-web:
	@cd apps/web && pnpm test

test-skill:
	@bash skills/flagsmith-agent-release/tests/test_release.sh
	@python3 -m unittest benchmarks.skill.tests.test_compare
	@python3 skills/flagsmith-agent-release/tests/validate_skill.py

test-e2e:
	@test "$${HEIMDALL_E2E_DISPOSABLE:-}" = heimdall-e2e || { printf '%s\n' 'ERROR: set HEIMDALL_E2E_DISPOSABLE=heimdall-e2e to opt into synthetic disposable-stack writes' >&2; exit 1; }
	@test -f scripts/test-e2e.py || { printf '%s\n' 'ERROR: scripts/test-e2e.py is not integrated yet' >&2; exit 1; }
	@python3 scripts/test-e2e.py

lint:
	@bash scripts/lint.sh

format:
	@bash scripts/format.sh

typecheck:
	@bash scripts/typecheck.sh

benchmark:
	@MODE='$(MODE)' LIMIT='$(LIMIT)' EXPERIMENT_ID='$(EXPERIMENT_ID)' IDEMPOTENCY_KEY='$(IDEMPOTENCY_KEY)' CONCURRENCY='$(CONCURRENCY)' \
	 MAX_TOTAL_TOKENS='$(MAX_TOTAL_TOKENS)' MAX_PROVIDER_CALLS='$(MAX_PROVIDER_CALLS)' \
	 MAX_COST_USD='$(MAX_COST_USD)' LIVE_APPROVED='$(LIVE_APPROVED)' SEED='$(SEED)' \
	 MAX_WAIT_SECONDS='$(MAX_WAIT_SECONDS)' bash scripts/benchmark.sh

benchmark-skill:
	@EVIDENCE='$(EVIDENCE)' bash scripts/benchmark-skill.sh

demo:
	@bash scripts/demo.sh

