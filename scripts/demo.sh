#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
make seed
make smoke

printf '%s\n' \
  'Demo flow:' \
  '1. Inspect the staging Flagsmith experiment and its real native status.' \
  '2. Compare immutable baseline and treatment releases.' \
  '3. Review the production sandbox proposal and exact policy checks.' \
  '4. Require explicit human approval before any mutation.' \
  '5. Verify upstream readback and evaluate the rollback proposal separately.'
