#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/lib.sh"

require_bin docker
require_bin python3
require_bin uv
require_bin pnpm
docker compose version >/dev/null
[[ -f "$ROOT/backend/pyproject.toml" ]] || fail "backend/pyproject.toml is missing; integrate the backend owner changes before setup"
[[ -f "$ROOT/packages/sdk/pyproject.toml" ]] || fail "packages/sdk/pyproject.toml is missing; integrate the SDK owner changes before setup"
[[ -f "$ROOT/apps/web/pnpm-lock.yaml" ]] || fail "apps/web/pnpm-lock.yaml is missing; integrate the web owner changes before setup"

python3 - "$ROOT/.env" "$ROOT/infrastructure/flagsmith/flagsmith.env" <<'PY'
import os
import secrets
import sys

root_env, flagsmith_env = sys.argv[1:]
secrets_by_name = {
    "HEIMDALL_DB_PASSWORD": secrets.token_hex(32),
    "HEIMDALL_OPERATOR_SECRET": secrets.token_hex(32),
    "HEIMDALL_OPERATOR_TOKEN": secrets.token_hex(32),
    "HEIMDALL_SESSION_SECRET": secrets.token_hex(32),
    "FLAGSMITH_DB_PASSWORD": secrets.token_hex(32),
    "FLAGSMITH_DJANGO_SECRET_KEY": secrets.token_hex(32),
    "FLAGSMITH_WAREHOUSE_SECRET": secrets.token_hex(32),
}

try:
    fd = os.open(root_env, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
except FileExistsError:
    print("Preserved existing .env (values not inspected).")
else:
    with os.fdopen(fd, "w") as file:
        for name, value in secrets_by_name.items():
            file.write(f"{name}={value}\n")
    print("Created .env with generated local secrets (values hidden).")

try:
    fd = os.open(flagsmith_env, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
except FileExistsError:
    print("Preserved existing infrastructure/flagsmith/flagsmith.env (values not inspected).")
else:
    with os.fdopen(fd, "w"):
        pass
    print("Created private Flagsmith environment file for later manual onboarding.")
PY

uv sync --locked --project "$ROOT/backend" --all-groups
uv sync --locked --project "$ROOT/packages/sdk" --all-groups
(cd "$ROOT/apps/web" && pnpm install --frozen-lockfile)

printf '%s\n' "Setup complete. Secrets are stored in ignored files and were not displayed."
