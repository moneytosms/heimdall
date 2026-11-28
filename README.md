# Heimdall

**Experiment. Govern. Release.** Heimdall is a planned self-hostable control plane for versioned AI agent releases, experiments and governed rollouts, using Flagsmith for live allocation.

## Current state

As of 2026-11-28, a clean-clone operator path and an integrated end-to-end demo have not been verified. In this scaffold, product Make targets are fail-closed placeholders; `make help` lists them, but they do not start Heimdall. Do not treat this repository as submission-ready. See the [submission evidence checklist](docs/submission.md) and [Flagsmith verification ledger](docs/flagsmith-contract.md) for dated evidence and gaps.

## Operator setup

There is no supported Heimdall launch procedure yet. The specified full local stack targets Docker Compose v2, Python 3.12 with `uv`, Node.js with `pnpm`, and about 8 GB of available memory. The upstream Flagsmith guide asks for at least 4 GB allocated to Docker by itself. These are specification targets; the integrated stack and pinned prerequisites have not been verified.

Use `make help` to inspect the current command interface. `make scaffold-check` is the scaffold check. Commands such as `make setup`, `make up`, `make smoke` and `make demo` are still placeholders in this revision. No stable application environment-variable interface or live benchmark procedure is published. Do not provide credentials or approve live spend until the owning implementation and its operator instructions are integrated.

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
