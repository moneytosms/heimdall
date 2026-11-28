#!/usr/bin/env bash
set -euo pipefail
printf 'ERROR: make %s is not implemented; see docs/briefs/ and SPEC §14.2.\n' "$1" >&2
exit 1
