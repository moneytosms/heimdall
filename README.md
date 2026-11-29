# Heimdall

**Experiment. Govern. Release.** Heimdall is a planned self-hostable control plane for versioned AI agent releases, experiments and governed rollouts, using Flagsmith for live allocation.

## Current state

As of 2026-11-29, W1 verified an isolated Flagsmith-only stack. I0 also verified a core-stack check at `feb2a61`: both databases were healthy, both migrations exited 0, Flagsmith `2.295.2` reported experimentation enabled, and API/web readiness checks returned HTTP 200. This used an explicit process-only Compose subset, not `make up`; the worker and `make smoke` were not run, and the stack has not been stopped. SDK event delivery, task outcomes and a working demo remain unverified. Do not treat the repository as submission-ready. See the [next steps](docs/NEXT_STEPS.md), [submission evidence checklist](docs/submission.md) and [Flagsmith verification ledger](docs/flagsmith-contract.md) for dated evidence and gaps.

## Operator setup

The W1 scripts define the local launch path below. I0 verified the core services with an explicit process-only Compose subset; full `make up`, worker startup, and `make smoke` still need verification. The specified full stack targets Docker Compose v2, `python3`, `uv` and `pnpm`; allocate about 8 GB for the full stack. Flagsmith alone needs at least 4 GB allocated to Docker according to its [local setup guide](https://docs.flagsmith.com/getting-started/run-locally-with-a-coding-agent).

1. Run `make setup`. It checks tools and required project files, creates `.env` with generated local stack secrets and an empty private `infrastructure/flagsmith/flagsmith.env` only when those files are missing, and installs locked backend, SDK and web dependencies. Existing config files are preserved without displaying their values.
2. Run `make up`. The stack binds to loopback by default: web `3000`, API `8002`, Flagsmith API `8000`, task processor `8001`. Override ports with `HEIMDALL_WEB_PORT`, `HEIMDALL_API_PORT`, `FLAGSMITH_API_PORT` and `FLAGSMITH_TASK_PORT`; leave occupied ports running.
3. Complete local Flagsmith onboarding in the dashboard: create the admin, organization, project and environments, then connect a database warehouse for staging and production. `make up` creates no flags or experiments. Put `FLAGSMITH_MANAGEMENT_TOKEN`, `FLAGSMITH_STAGING_ENV_KEY` and `FLAGSMITH_PRODUCTION_ENV_KEY` in the private `infrastructure/flagsmith/flagsmith.env`; never commit their values.
4. Export those three Flagsmith settings in your shell, then run `make doctor` and `make smoke`:
   ```bash
   set -a; source infrastructure/flagsmith/flagsmith.env; set +a
   make doctor
   make smoke
   ```
   Smoke checks both migrations, API/web health, Flagsmith experimentation, read-only warehouse connections and an SDK fetch of staging environment flags with events disabled. It writes no flags, metrics or events and does not test identity assignment or native event delivery.
5. Use `make dev` for hot reload, `make logs SERVICE=api` to inspect API logs, and `make down` to stop containers while preserving volumes.

Check `make help` for current targets. `make benchmark` requires explicit budget authorization before any live model run. The clean-clone launch and full application stack remain pending I0 verification.

## Target architecture

This diagram is the specified design, not a claim that the components are integrated:

```mermaid
flowchart LR
  UI[Web dashboard] --> API[Heimdall API]
  API --> DB[(Heimdall PostgreSQL)]
  API --> FS[Flagsmith]
  API --> W[Bounded benchmark worker]
  W --> SDK[Python SDK]
  SDK --> API
  SDK --> FS
  W --> LLM[OpenAI-compatible model endpoint]
  SKILL[Standalone CLI skill] --> FS
```

Flagsmith owns live flag state, identity assignment and native experiment state. Heimdall is intended to own immutable release manifests, policies, approved operations, benchmark jobs, run evidence and audit history. A live mutation must be explicitly approved, checked against its exact proposal and fresh state, then read back from Flagsmith. See the [contracts](contracts/README.md) and [SPEC](SPEC.md).

## Four tracks

1. **Track 01 — Test Something Real:** native Flagsmith experimentation with actual agent task outcomes.
2. **Track 02 — AI Agents and Feature Flags:** a Release Inspector that proposes changes for a human to approve.
3. **Track 03 — Build on Open Source Flagsmith:** self-hosted Flagsmith with a reusable Python SDK.
4. **Track 04 — Flagsmith Agent Skills:** a standalone Flagsmith CLI skill with measured token evidence.

Track evidence is incomplete. The [submission guide](docs/submission.md) separates recorded sandbox observations from product acceptance evidence.

## Project documents

- [Submission checklist and target demo guide](docs/submission.md)
- [Flagsmith verification ledger](docs/flagsmith-contract.md)
- [Architecture and implementation requirements](SPEC.md)
- [Shared contracts](contracts/README.md)
- [Worker briefs](docs/briefs/README.md)
- [Toggle Wars tracks and judging](https://www.wemakedevs.org/hackathons/flagsmith)
- [Official hackathon rules](https://www.wemakedevs.org/hackathons/flagsmith/rules)
