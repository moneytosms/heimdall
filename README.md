# Heimdall

![Heimdall release control plane: immutable SHA-256 release, exact-hash approval gate, Flagsmith 90/10 canary readback, and audit timeline](assets/readme/hero.svg)

**Experiment. Govern. Release.** Heimdall is a self-hostable control plane for AI agent behaviour. It treats each agent configuration (prompt, model profile, tools, skills, limits) as an immutable release, runs native Flagsmith experiments between releases, and changes live traffic only through operations that a human approves by exact hash and Heimdall verifies by readback.

[Live Showcase](https://moneytosms.github.io/heimdall/) | [Usage Guide](https://moneytosms.github.io/heimdall/guide/) | [Demo Video (YouTube)](https://youtu.be/tHo0_PdxZ8I) | [License: MIT](LICENSE)

## Why

Changing an agent's prompt or skills is a behavioural release, but it usually ships as an untracked config edit. Heimdall gives those changes the same discipline as code releases:

- **Versioned behaviour.** A release manifest is immutable and content-addressed (SHA-256). The Flagsmith flag value is a release UUID, so an agent switches behaviour without a redeploy and every run is pinned to one release.
- **Native experiments.** Flagsmith owns allocation and experiment state. Heimdall never buckets users itself.
- **Governed mutations.** Every rollout, experiment start or rollback is a proposal with deterministic policy checks and a SHA-256 hash over the exact change and the observed upstream state. Nothing changes until an operator approves that hash; approval re-reads state and blocks on drift, then reads the result back from Flagsmith.
- **Honest failure.** Uncertain writes become `needs_reconciliation`, never silent success. Reconciliation is GET-only and never replays a mutation. Rollback is its own approved operation.

## How Flagsmith is used

| Flagsmith capability | Heimdall use |
|---|---|
| Multivariate flag (`heimdall_support_agent_release`) | Value is the stable release UUID; a keyed option (`treatment`) holds the candidate release UUID. |
| Percentage allocation per environment | Production canary and rollback, proposed and verified by Heimdall. |
| Experimentation (beta) | Experiment created disabled (`experiment_rollout.enabled:false`), then started by a separate approved operation. |
| Experiment metrics and warehouse | Occurrence metric `support_task_success`; Postgres warehouse with `source: flagsmith_database`. |
| Identity evaluation (Python SDK) | Runtime assignment for agents and post-mutation verification on sample identities. |
| Management API | Read state, snapshot, mutate and read back. Pinned against self-hosted Flagsmith `2.295.2`. |

Tested calls, payload shapes and upstream quirks are recorded in the [Flagsmith verification ledger](docs/flagsmith-contract.md).

## Architecture

![Heimdall system architecture showing Web Console, Heimdall API, PostgreSQL, self-hosted Flagsmith 2.295.2, Bounded Worker, Python SDK, and Standalone CLI Skill](assets/readme/architecture.svg)

| Path | Contents |
|---|---|
| `backend/` | FastAPI, SQLAlchemy and Alembic: releases, policies, operations, audit, native Flagsmith adapter, Release Inspector |
| `apps/web/` | Next.js operator console |
| `packages/sdk/` | Python SDK: runtime resolution, Flagsmith identity evaluation, run reporting |
| `examples/support-agent/` | Synthetic support agent with fixture-backed tools |
| `experiments/` | Datasets and the bounded paired benchmark worker |
| `skills/flagsmith-agent-release/` | Standalone Flagsmith CLI skill (works without Heimdall) |
| `infrastructure/`, `compose.yaml`, `scripts/` | Self-hosted stack, setup, smoke and helper commands |
| `contracts/` | API, manifest and fixture contracts |

## Verified status

Recorded on 2026-11-29 against a local stack with self-hosted Flagsmith `2.295.2`. Only what is listed under "Verified" was observed.

**Verified**

| Flow | Evidence |
|---|---|
| Stack health | `make smoke` exit 0: migrations, API, web, Flagsmith experimentation, read-only warehouses and an SDK flag fetch with events disabled. |
| Releases | One agent with two immutable releases; the release diff shows the candidate adds one skill. |
| Native experiment create | Created disabled. The first readback was unverified because of an upstream response-shape difference; after the fix a GET-only reconcile verified it (`mutation_replayed: false`). |
| Native experiment start | Separate approved operation; readback `running`, rollout enabled. 400 sample staging identities: 204 control, 196 treatment. |
| 10% production canary | Approved by hash; readback 90/10. 400 sample identities: 366 control, 34 treatment (8.5%). |
| Rollback | Separate approved operation restoring the pre-canary snapshot; readback 100/0, 400 of 400 sample identities on control. |
| Audit | Every proposal, approval, execution and reconciliation appears in the audit timeline. |

**Not yet measured**

- LLM task outcomes. The paired benchmark has not run, so no release is claimed to be better.
- SDK exposure and conversion events, and native experiment results.
- A live Release Inspector session and the standalone CLI skill's live run and token benchmark.

## Run it locally

Requirements: Docker Compose v2, `python3`, `uv`, `pnpm` and Node.js 22.15 or newer (web tests need `zlib` zstd support), with about 8 GB available to Docker (Flagsmith alone needs at least 4 GB).

1. Install dependencies and create private local config. Existing config is preserved and never printed.
   ```bash
   make setup
   ```
2. Start the stack with the generated config exported (process mode):
   ```bash
   set -a; source .env; set +a
   HEIMDALL_CONFIG_MODE=process make up
   ```
   Services bind to loopback: web `3000`, API `8002`, Flagsmith `8000` and task processor `8001`. Override with `HEIMDALL_WEB_PORT`, `HEIMDALL_API_PORT`, `FLAGSMITH_API_PORT` and `FLAGSMITH_TASK_PORT`.
3. Onboard Flagsmith (dashboard or management API). `make up` creates no Flagsmith objects, and `make seed` is not implemented yet.
   - An admin user, organisation, project, and `staging` and `production` environments.
   - A Postgres warehouse connection for each environment with source `flagsmith_database`.
   - A multivariate flag `heimdall_support_agent_release` whose value is the stable release UUID, with an option keyed `treatment` holding the candidate release UUID at 0%.
   - An occurrence metric in staging whose event name is the experiment's primary metric.
4. Export the Flagsmith settings privately (never commit them), then check the stack:
   ```bash
   export FLAGSMITH_MANAGEMENT_TOKEN=... FLAGSMITH_STAGING_ENV_KEY=... FLAGSMITH_PRODUCTION_ENV_KEY=...
   export HEIMDALL_FLAGSMITH_MANAGEMENT_AUTH_SCHEME=Token
   make doctor
   make smoke
   ```
5. Open `http://localhost:3000` and sign in with the operator secret from your local config. Register the agent, releases and environments through the API ([contract](contracts/api.md)). An environment stores the *name* of the variable holding its Flagsmith key (`environment_key_ref`), never the key.

Other commands: `make dev` (hot reload), `make logs SERVICE=api`, `make down` (stops containers, keeps volumes) and `make help`.

## Development

```bash
make test        # deterministic tests; no paid APIs or network model calls
make lint
make typecheck
make test-e2e    # only against an opted-in disposable stack
```

`make benchmark` makes live model calls and requires explicit call, token and cost ceilings plus server-side opt-in (`HEIMDALL_BENCHMARK_ENABLED=true`).

## Safety model

- Secrets stay server-side; the browser never receives the backend operator token.
- The Release Inspector can only read state and create proposals. It cannot approve, run shell or SQL, or fetch arbitrary URLs.
- Offline benchmark runs emit no native Flagsmith events.
- Missing metrics, tokens or costs are reported as unknown, never as zero.

## Documentation

- [Live Showcase](https://moneytosms.github.io/heimdall/) and [Usage Guide](https://moneytosms.github.io/heimdall/guide/)
- [Final Demo Video (YouTube)](https://youtu.be/tHo0_PdxZ8I)
- [Architecture and requirements](SPEC.md)
- [API and manifest contracts](contracts/README.md)
- [Flagsmith verification ledger](docs/flagsmith-contract.md)
- [Design decisions](docs/DECISIONS.md)
- [Standalone CLI skill](skills/flagsmith-agent-release/SKILL.md)

## License

MIT. See [LICENSE](LICENSE) and [third-party notices](THIRD_PARTY_NOTICES.md).
