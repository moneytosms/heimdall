#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/lib.sh"

[[ -f "$ROOT/infrastructure/flagsmith/flagsmith.env" ]] || fail "local configuration missing; run make setup first"

# Compose needs interpolation even for `down`; these process-only placeholders
# are used only when the generated local config is absent.
export HEIMDALL_DB_PASSWORD="${HEIMDALL_DB_PASSWORD:-unused-for-down}"
export HEIMDALL_OPERATOR_SECRET="${HEIMDALL_OPERATOR_SECRET:-unused-for-down}"
export HEIMDALL_OPERATOR_TOKEN="${HEIMDALL_OPERATOR_TOKEN:-unused-for-down}"
export HEIMDALL_SESSION_SECRET="${HEIMDALL_SESSION_SECRET:-unused-for-down}"
export FLAGSMITH_DB_PASSWORD="${FLAGSMITH_DB_PASSWORD:-unused-for-down}"
export FLAGSMITH_DJANGO_SECRET_KEY="${FLAGSMITH_DJANGO_SECRET_KEY:-unused-for-down}"
export FLAGSMITH_WAREHOUSE_SECRET="${FLAGSMITH_WAREHOUSE_SECRET:-unused-for-down}"

compose down
