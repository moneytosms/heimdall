#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/lib.sh"
require_config
require_build_filters
check_ports_free app

compose --profile app up -d --build
wait_for_service_exit heimdall-migrate
wait_for_service_exit flagsmith-migrate
wait_for_http "http://127.0.0.1:${FLAGSMITH_API_PORT}/health/liveness/" "Flagsmith"
wait_for_flagsmith_experimentation
wait_for_http "http://127.0.0.1:${HEIMDALL_API_PORT}/health/ready" "Heimdall API"
wait_for_http "http://127.0.0.1:${HEIMDALL_WEB_PORT}/api/health/ready" "Heimdall API via web proxy"
wait_for_http "http://127.0.0.1:${HEIMDALL_WEB_PORT}/" "Heimdall web"

printf '%s\n' "Stack ready: web http://127.0.0.1:${HEIMDALL_WEB_PORT}, API http://127.0.0.1:${HEIMDALL_API_PORT}, Flagsmith http://127.0.0.1:${FLAGSMITH_API_PORT}"
printf '%s\n' "First Flagsmith setup: open the dashboard and create the local admin, organization, project, environments, and database warehouse connections. No flags or experiments were created."
printf '%s\n' "Store the management token and staging/production environment keys in infrastructure/flagsmith/flagsmith.env. Load with: set -a; source infrastructure/flagsmith/flagsmith.env; set +a"
printf '%s\n' "Keep those values private. No feature flags or experiments were created."
