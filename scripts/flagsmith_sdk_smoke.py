#!/usr/bin/env python3
"""Perform a read-only Flagsmith environment fetch using the pinned Python SDK."""

from __future__ import annotations

import os
import sys

from flagsmith import Flagsmith


environment_key = os.environ.get("FLAGSMITH_STAGING_ENV_KEY", "")
api_url = os.environ.get("FLAGSMITH_API_URL", "")
if not environment_key:
    print("ERROR: export FLAGSMITH_STAGING_ENV_KEY from the local Flagsmith environment file", file=sys.stderr)
    raise SystemExit(1)
if not api_url:
    print("ERROR: FLAGSMITH_API_URL is required", file=sys.stderr)
    raise SystemExit(1)

try:
    client = Flagsmith(
        environment_key=environment_key,
        api_url=api_url,
        enable_events=False,
        enable_analytics=False,
    )
    flags = client.get_environment_flags()
except Exception as error:  # noqa: BLE001 - report no SDK response or credential data
    print(f"ERROR: Flagsmith SDK read failed ({type(error).__name__})", file=sys.stderr)
    raise SystemExit(1) from None

if flags is None:
    print("ERROR: Flagsmith SDK returned no environment flags", file=sys.stderr)
    raise SystemExit(1)

print("OK  Flagsmith Python SDK fetched staging environment flags (read-only; events disabled)")
