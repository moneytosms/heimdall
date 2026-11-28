# Flagsmith verification ledger

Status: documentation reviewed 2026-11-28; **no pinned versions, upstream calls, running stack, experiment, events or rollback verified**. Docker daemon and Compose respond locally; ports 3000, 8000, 8001 and 8002 had no listening TCP sockets at inspection. This is not a full preflight or integration test.

Official [local setup](https://docs.flagsmith.com/getting-started/run-locally-with-a-coding-agent) requires Docker Compose v2 and 4 GB for Flagsmith, checks liveness and migration success, bootstraps onboarding and connects each environment to a warehouse. [Self-hosting](https://docs.flagsmith.com/experimentation/self-hosting) documents `EXPERIMENTATION_ENABLED=true`, PostgreSQL-backed Flagsmith database event storage for evaluation, and SDK events base ending `/api/`. [Experiment setup](https://docs.flagsmith.com/experimentation/set-up-with-a-coding-agent) documents CLI v2+, keyed variations and experiment lifecycle. [SDK instrumentation](https://docs.flagsmith.com/experimentation/run-an-experiment) documents Python flagsmith >=6.3.0, same identity for exposures and conversions, and flushing buffered events. These are documentation findings, not tested implementation calls.

## Critical path, W1 with W2/W4

1. Select and pin compatible upstream Compose images, CLI and Python SDK; record exact versions and source. Do not assume upstream `main` is reproducible.
2. Start isolated sandbox; check liveness, migration exit, version and experimentation enabled. Bootstrap only the authorized sandbox, protecting credentials. Connect staging and production warehouses and verify status.
3. In staging, follow the official experiment setup guide for keyed multivariate flag, occurrence metric and two-arm experiment. Explicit operator approval is required for mutations and start. Capture sanitized commands, payloads, IDs, response and readback.
4. Instrument actual SDK exposure and conversion using identical synthetic identity; flush and verify both arms, events and native results or pending status. Never write Flagsmith tables or invent outcomes.
5. In a separate production-named sandbox, approve and test allocation, readback, identity evaluations and approved rollback including residual overrides. If unsupported, stop and report.
6. Append tested versions, exact sanitized calls, date, outputs and unresolved limitations here through lead integration. No credentials, raw keys or customer data.

Live experiments require explicit budget approval and BYOK. No actual measured integration can be claimed from documentation alone.
