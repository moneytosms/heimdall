# Interfaces are deliberately fail-closed until the owning worker implements them.
.PHONY: help scaffold-check setup doctor up dev migrate seed smoke logs down test test-api test-sdk test-web test-e2e lint format typecheck benchmark benchmark-skill demo
.DEFAULT_GOAL := help

help:
	@printf '%s\n' 'Scaffold: make scaffold-check' 'Pending implementation: setup doctor up dev migrate seed smoke logs down test test-api test-sdk test-web test-e2e lint format typecheck benchmark benchmark-skill demo '

scaffold-check:
	@python3 scripts/check-scaffold.py

setup:
	@bash scripts/not-implemented.sh setup

doctor:
	@bash scripts/not-implemented.sh doctor

up:
	@bash scripts/not-implemented.sh up

dev:
	@bash scripts/not-implemented.sh dev

migrate:
	@bash scripts/not-implemented.sh migrate

seed:
	@bash scripts/not-implemented.sh seed

smoke:
	@bash scripts/not-implemented.sh smoke

logs:
	@bash scripts/not-implemented.sh logs

down:
	@bash scripts/not-implemented.sh down

test:
	@bash scripts/not-implemented.sh test

test-api:
	@bash scripts/not-implemented.sh test-api

test-sdk:
	@bash scripts/not-implemented.sh test-sdk

test-web:
	@bash scripts/not-implemented.sh test-web

test-e2e:
	@bash scripts/not-implemented.sh test-e2e

lint:
	@bash scripts/not-implemented.sh lint

format:
	@bash scripts/not-implemented.sh format

typecheck:
	@bash scripts/not-implemented.sh typecheck

benchmark:
	@bash scripts/not-implemented.sh benchmark

benchmark-skill:
	@bash scripts/not-implemented.sh benchmark-skill

demo:
	@bash scripts/not-implemented.sh demo

