#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/lib.sh"
require_config

api_service=api
if [[ -z "$(compose ps --quiet api 2>/dev/null || true)" ]]; then
  api_service=api-dev
fi
[[ -n "$(compose ps --quiet "$api_service" 2>/dev/null || true)" ]] || fail "Heimdall API is not running; start the stack first"

compose exec -T \
  -e "MODE=${MODE:-}" \
  -e "LIMIT=${LIMIT:-}" \
  -e "EXPERIMENT_ID=${EXPERIMENT_ID:-}" \
  -e "IDEMPOTENCY_KEY=${IDEMPOTENCY_KEY:-}" \
  -e "CONCURRENCY=${CONCURRENCY:-}" \
  -e "MAX_TOTAL_TOKENS=${MAX_TOTAL_TOKENS:-}" \
  -e "MAX_PROVIDER_CALLS=${MAX_PROVIDER_CALLS:-}" \
  -e "MAX_COST_USD=${MAX_COST_USD:-}" \
  -e "LIVE_APPROVED=${LIVE_APPROVED:-}" \
  -e "SEED=${SEED:-42}" \
  -e "MAX_WAIT_SECONDS=${MAX_WAIT_SECONDS:-}" \
  "$api_service" python - < "$ROOT/scripts/benchmark.py"
