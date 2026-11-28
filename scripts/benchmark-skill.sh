#!/usr/bin/env bash
set -euo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"

[[ -n "${EVIDENCE:-}" ]] || {
  printf '%s\n' 'ERROR: set EVIDENCE to a real approved skill-run evidence file' >&2
  exit 1
}
[[ -f "$EVIDENCE" ]] || {
  printf '%s\n' 'ERROR: EVIDENCE file not found; benchmark-skill does not fabricate run data' >&2
  exit 1
}

python3 "$ROOT/benchmarks/skill/compare.py" --input "$EVIDENCE" --output-dir "$ROOT/benchmarks/skill/results"
