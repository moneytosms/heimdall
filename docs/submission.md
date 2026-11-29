# Evidence map

Evidence snapshot: 2026-11-29, local stack (`heimdall-local`) with self-hosted Flagsmith `2.295.2`. This page maps each Heimdall capability to observed evidence and open gaps. It is not a completion claim. Exact calls, IDs and upstream behaviours are in the [Flagsmith verification ledger](flagsmith-contract.md); acceptance criteria are in [SPEC §15.1](../SPEC.md#151-mandatory-end-to-end-acceptance).

## Capabilities

| Capability | Observed evidence | Open gaps | Status |
|---|---|---|---|
| Measured experiment | Native experiment 1 created disabled, verified by GET-only reconcile and started by a separate approved operation; readback `running`. 400 staging identity evaluations: 204 control, 196 treatment. | LLM task outcomes, SDK exposure and conversion events, native results. No winner is claimed. | Wiring verified; outcomes not measured |
| Governed release workflow | Proposal, policy checks, exact-hash approval, fresh-state recheck, readback and audit for create, start, 10% production canary (readback 90/10; 34 of 400 identities on treatment) and rollback (readback 100/0; 400 of 400 on control). | A live Release Inspector session preparing a proposal. | Verified for operator-driven proposals |
| Self-hosted platform and SDK | Compose stack with Flagsmith `2.295.2`; `make smoke` exit 0 (migrations, health, warehouses, read-only SDK fetch). Three upstream response differences handled with tests. | SDK runtime assignment and event delivery in a live run; `make seed`. | Stack verified; SDK live path open |
| Standalone CLI skill | Deterministic tests for inspect, plan, approve-by-hash, apply and rollback proposal. | Authenticated CLI run in a sandbox, approved mutation and rollback, real token measurements. | Tests only |

Identity evaluation counts verify allocation, not task outcomes. Do not present them as experiment results.

## Readiness checklist

- [x] Fresh-clone `make up` and `make smoke` pass with process-mode configuration.
- [x] Staging experiment, production canary and rollback verified by readback and sample identity evaluations.
- [x] README covers setup, Flagsmith usage, verified status and limitations.
- [x] MIT license, third-party notices and lockfiles are present.
- [ ] Live benchmark with operator-approved budget; provider, model, sample size and observed tokens recorded without secrets.
- [ ] SDK exposure and conversion delivery, and native result readback.
- [ ] Standalone skill benchmark with real baseline and treatment transcripts and token counts.
- [ ] `make doctor` and clean-clone `make test-e2e` rerun at the current tip.

## Evidence locations

| Artifact | Location | Status |
|---|---|---|
| Flagsmith versions, calls, IDs and limitations | [Flagsmith ledger](flagsmith-contract.md) | Current |
| Experiment methodology and run evidence | `experiments/reports/` | No measured runs yet |
| Skill token logs | `benchmarks/skill/results/` | No measured runs yet |

## Demo video

- [Heimdall demo walkthrough (unlisted)](https://youtu.be/tHo0_PdxZ8I)
