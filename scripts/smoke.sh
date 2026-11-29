#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/lib.sh"
require_config

wait_for_service_exit heimdall-migrate
wait_for_service_exit flagsmith-migrate
require_http "http://127.0.0.1:${FLAGSMITH_API_PORT}/health/liveness/" "Flagsmith liveness"
check_flagsmith_experimentation
require_http "http://127.0.0.1:${HEIMDALL_API_PORT}/health/ready" "Heimdall API readiness"
require_http "http://127.0.0.1:${HEIMDALL_WEB_PORT}/api/health/ready" "Heimdall API readiness via web proxy"
require_http "http://127.0.0.1:${HEIMDALL_WEB_PORT}/" "Heimdall web"

api_service=api
if [[ -z "$(compose ps --quiet api 2>/dev/null || true)" ]]; then
  api_service=api-dev
fi
if [[ -z "$(compose ps --quiet "$api_service" 2>/dev/null || true)" ]]; then
  fail "Heimdall API container is not running"
fi

compose exec -T "$api_service" python - <<'PY'
import json
import os
import sys
import urllib.error
import urllib.request

token = os.environ.get("FLAGSMITH_MANAGEMENT_TOKEN", "")
auth_scheme = os.environ.get("HEIMDALL_FLAGSMITH_MANAGEMENT_AUTH_SCHEME", "Token")
environment_keys = {
    "staging": os.environ.get("FLAGSMITH_STAGING_ENV_KEY", ""),
    "production": os.environ.get("FLAGSMITH_PRODUCTION_ENV_KEY", ""),
}
missing = [name for name, key in environment_keys.items() if not key]
if not token or missing:
    print("ERR Flagsmith onboarding incomplete; use the local dashboard and connect both warehouses")
    sys.exit(1)
if auth_scheme not in {"Api-Key", "Token"}:
    print("ERR Flagsmith management auth scheme must be Token or Api-Key")
    sys.exit(1)

for name, environment_key in environment_keys.items():
    request = urllib.request.Request(
        f"http://flagsmith:8000/api/v1/environments/{environment_key}/warehouse-connections/",
        headers={"Authorization": f"{auth_scheme} {token}"},
    )
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            data = json.load(response)
    except (urllib.error.URLError, json.JSONDecodeError):
        print(f"ERR Flagsmith {name} warehouse read failed")
        sys.exit(1)
    connections = data if isinstance(data, list) else data.get("results", [])
    if not connections or any(item.get("status") != "connected" for item in connections):
        print(f"ERR Flagsmith {name} warehouse is missing or not connected")
        sys.exit(1)
    print(f"OK  Flagsmith {name} warehouse connected (read-only)")

print("OK  Flagsmith authenticated readback passed; no flags, events, or metrics were written")
PY

if [[ -z "${FLAGSMITH_STAGING_ENV_KEY:-}" ]]; then
  fail "export FLAGSMITH_STAGING_ENV_KEY from infrastructure/flagsmith/flagsmith.env; values are not displayed"
fi
FLAGSMITH_API_URL="http://127.0.0.1:${FLAGSMITH_API_PORT}/api/v1/" \
  uv run --locked --project "$ROOT/packages/sdk" python "$ROOT/scripts/flagsmith_sdk_smoke.py"

printf '%s\n' "Smoke passed. SDK event delivery still requires an explicitly approved experiment and synthetic identity cohort."
