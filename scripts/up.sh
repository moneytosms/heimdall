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
if [[ "${HEIMDALL_CONFIG_MODE:-file}" == process ]]; then
  printf '%s\n' 'Process config mode used exported environment only; no local environment file was loaded.'
else
  printf '%s\n' "Store FLAGSMITH_MANAGEMENT_TOKEN, FLAGSMITH_STAGING_ENV_KEY, and FLAGSMITH_PRODUCTION_ENV_KEY in infrastructure/flagsmith/flagsmith.env. Export them before make up to configure API access; then run make smoke."
  printf '%s\n' "Export with: set -a; source infrastructure/flagsmith/flagsmith.env; set +a"
fi
printf '%s\n' "Keep those values private. No feature flags or experiments were created."
