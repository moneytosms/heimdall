#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
(cd "$ROOT/backend" && uv run --locked ruff format app migrations tests)
uv run --locked --project "$ROOT/packages/sdk" ruff format "$ROOT/packages/sdk/src" "$ROOT/packages/sdk/tests"
(cd "$ROOT/apps/web" && pnpm format)
