#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
make scaffold-check
python3 -m unittest discover -s scripts/tests -p 'test_*.py'
make test-api
make test-sdk
python3 -m unittest discover -s experiments/tests -p 'test_*.py'
make test-web
make test-skill
