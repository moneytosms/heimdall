# Worker handoff

Goal: one verified end-to-end P0 slice across the four capabilities. Constraints: SPEC and AGENTS.md govern; contracts are lead-owned; no invented integrations, outcomes or unauthorized mutations. Acceptance: SPEC §15.1, real smoke, tests and evidence; incomplete work is reported, not represented as success. Unresolved questions: compatible pinned Flagsmith versions, native result timing, exact mutation/rollback semantics, runtime/job envelopes and actual benchmark budget. Escalate these to lead immediately.

The six worker branches have isolated Git worktrees under the ignored `.worktrees/` directory in the repository. These are separate checkouts of the same monorepo; see `git worktree list`. The sibling-directory examples in SPEC §16.1 describe the original layout. Each worker reads AGENTS.md, its brief, relevant SPEC sections and contracts; owns only named paths; commits scoped changes and reports exact tests, failures and contract changes. Do not edit another worker's paths, shared contracts or lead docs. Propose interface changes to lead. Each worker uses a separate Compose project and ports, or coordinates access to W1's integration stack. No shared production credentials.

| Worker | Exclusive ownership | Dependencies |
|---|---|---|
| [W1 infra](infra.md) | `infrastructure/flagsmith/`, `compose.yaml`, `scripts/`, Makefile | scaffold; joint spike with W2/W4 |
| [W2 backend](backend.md) | `backend/` including all migrations | contracts, W1 spike |
| [W3 frontend](frontend.md) | `apps/web/` | fixtures first, then W2 |
| [W4 SDK](sdk.md) | `packages/sdk/`, `examples/support-agent/` | contracts, W1 spike, W2 runtime |
| [W5 experimentation](experimentation.md) | `experiments/` | W2 jobs, W4 runner |
| [W6 skill](skill.md) | `skills/flagsmith-agent-release/`, `benchmarks/skill/` | W1 CLI version/sandbox |

Lead alone owns `contracts/`, root configuration other than Makefile/Compose, `.github/`, README, notices and `docs/`, including integrating tested Flagsmith findings. Workers can provide patches or evidence for lead, not edit those paths. W2 owns Inspector implementation; W6 owns standalone skill only. W5 supplies harness interface without backend migrations. W1 owns root commands, coordinating dependency commands with other owners.

Integration order: W1/lead contracts and real Flagsmith spike → W2 API/migrations → W4 SDK → W5 benchmark → W3 frontend → W6 skill; W3/W6 work in parallel on fixtures and isolated sandbox. Run each owner's tests on integration, then full deterministic tests, lint, typecheck and real `make smoke`; perform approved sandbox E2E and capture actual evidence. Start measured runs early once the upstream gate is proven and budget authorized. Preserve P0 over polish; submission is Nov 29 20:00 IST.
