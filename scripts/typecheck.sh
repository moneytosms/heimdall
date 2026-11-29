#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
(cd "$ROOT/backend" && uv run --locked python -m compileall -q app migrations)
uv run --locked --project "$ROOT/packages/sdk" python -m compileall -q "$ROOT/packages/sdk/src"
(cd "$ROOT/apps/web" && pnpm typecheck)
