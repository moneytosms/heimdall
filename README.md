# Heimdall

**Experiment. Govern. Release.** Heimdall is a planned self-hostable control plane for versioned AI agent releases, experiments and governed rollouts, using Flagsmith for live allocation.

## Current state

As of 2026-11-29, I0 verified process-config `make up` at `4390ecd`: both migrations exited 0, the API/web/worker and databases were healthy, and Flagsmith `2.295.2` reported experimentation enabled. I0's final `make test`, lint, typecheck and web build passed at `d2f8688`; backend reported 68 tests and support-agent 21 tests passed. Q1 verified clean-clone process-config `make up`, `make test-e2e` and the fixed `make down` at `2f855c0`; both migrations exited 0 and the two QA volumes were preserved. The process-only secrets were discarded when Q1's shell closed, so the preserved QA volumes are not confirmed restart-ready. I0's `make smoke` exited 2 after health checks because Flagsmith admin and environment keys had not been configured. No real Flagsmith events, model calls or upstream writes occurred. The E2E used one synthetic agent and two immutable releases; browser review showed only the logged-out login view, with no fixture banner. No experiment outcome or working demo is established. Do not treat the repository as submission-ready. See the [next steps](docs/NEXT_STEPS.md), [submission evidence checklist](docs/submission.md) and [Flagsmith verification ledger](docs/flagsmith-contract.md) for dated evidence and gaps.

## Operator setup

The W1 scripts define the local launch path below. Q1 verified clean-clone `make up` in process-config mode and `make down`; a successful `make smoke` still needs local Flagsmith onboarding. The specified full stack targets Docker Compose v2, `python3`, `uv` and `pnpm`; allocate about 8 GB for the full stack. Flagsmith alone needs at least 4 GB allocated to Docker according to its [local setup guide](https://docs.flagsmith.com/getting-started/run-locally-with-a-coding-agent).

1. Run `make setup`. It checks tools and required project files, creates `.env` with generated local stack secrets and an empty private `infrastructure/flagsmith/flagsmith.env` only when those files are missing, and installs locked backend, SDK and web dependencies. Existing config files are preserved without displaying their values.
2. To use the process-config mode verified by I0, export the generated local config and run `make up`:
   ```bash
   set -a; source .env; set +a
   HEIMDALL_CONFIG_MODE=process make up
   ```
   Keep these generated values available in the shell for restarts and cleanup. The stack binds to loopback by default: web `3000`, API `8002`, Flagsmith API `8000`, task processor `8001`. Override ports with `HEIMDALL_WEB_PORT`, `HEIMDALL_API_PORT`, `FLAGSMITH_API_PORT` and `FLAGSMITH_TASK_PORT`; leave occupied ports running.
3. Complete local Flagsmith onboarding in the dashboard: create the admin, organization, project and environments, then connect a database warehouse for staging and production. `make up` creates no flags or experiments. Put `FLAGSMITH_MANAGEMENT_TOKEN`, `FLAGSMITH_STAGING_ENV_KEY` and `FLAGSMITH_PRODUCTION_ENV_KEY` in the private `infrastructure/flagsmith/flagsmith.env`; never commit their values.
4. Export those three Flagsmith settings in your shell, then run `make doctor` and `make smoke`:
   ```bash
   set -a; source infrastructure/flagsmith/flagsmith.env; set +a
   make doctor
   make smoke
   ```
   Smoke checks both migrations, API/web health, Flagsmith experimentation, read-only warehouse connections and an SDK fetch of staging environment flags with events disabled. In I0's run, these health checks passed but smoke exited 2 at the missing Flagsmith credentials/warehouse configuration; it wrote no flags, metrics or events and did not test identity assignment or native event delivery.
5. Use `make dev` for hot reload, `make logs SERVICE=api` to inspect API logs, and `make down` to stop services while preserving volumes. I0's first `make down` left app-profile services; the fix merged by `2f855c0` passed Q1 cleanup with zero project containers and both volumes preserved.

Check `make help` for current targets. `make benchmark` requires explicit budget authorization before any live model run. I0 reports `make test`, lint, typecheck and web build passed; backend tests reported 68 passed and support-agent tests 21 passed. Q1 clean-clone `make up`, `make test-e2e` and `make down` passed. `make doctor` remains unverified; smoke after local Flagsmith onboarding, live experiment evidence and a demo recording remain outstanding.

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
