# Submission readiness and demo guide

**Evidence snapshot: 2026-11-28.** This is a checklist, not a completion claim. W1's Flagsmith-only scratch stack was verified; I0's first integrated Compose attempt stopped before containers started because Compose 5.6.1 treated an absent optional Flagsmith env file as required. W1 committed a process-config fix at `1190be4`; static checks and config rendering pass, but no full Heimdall stack was started. I0's stack rerun is pending. Track statuses below distinguish owner-reported implementation checks, recorded sandbox observations and product acceptance evidence. See the [Flagsmith verification ledger](flagsmith-contract.md) for source notes and the [SPEC acceptance criteria](../SPEC.md#151-mandatory-end-to-end-acceptance).

## Official submission requirements

The [official rules](https://www.wemakedevs.org/hackathons/flagsmith/rules) require a public GitHub repository, a README with setup steps and how Flagsmith is used, and a short video of the working project. Teams may enter more than one of the four [official tracks](https://www.wemakedevs.org/hackathons/flagsmith); register every member of a team of 1–4 and submit one project. The deadline is **2026-11-29 at 20:00 IST**. This project targets a 2–3 minute demo as described in [SPEC §16.3](../SPEC.md#163-demo-storyboard-23-min-target).

## Track evidence

| Track | Evidence required for the demo | Current recorded state | Status |
|---|---|---|---|
| 01. Test Something Real | Running staging experiment, real SDK exposures and conversions for the same synthetic identities, real LLM task results, native result readback and limitations | The ledger records a staging experiment and 40 identity assignments (21 candidate, 19 control). It also records 39 synthetic conversions, zero persisted exposures, empty native results and no measured LLM task outcomes. | **Not demonstrated** |
| 02. AI Agents and Feature Flags | Actual Flagsmith state, exact proposal and hash, fresh policy check, human approval, operation audit and upstream readback | Inspector foundations and fake-transport checks are owner-reported through `0a1b1e6` (29 focused tests and Ruff checks passed). No live provider request, approved upstream mutation, audit/readback flow or rollback is evidenced. The staging setup was not an Inspector workflow. | **Not demonstrated** |
| 03. Build on Open Source Flagsmith | Reproducible product Compose setup, working SDK runtime assignment and verified exposure/conversion delivery | W1 verified a Flagsmith-only scratch stack: migrations succeeded, Flagsmith `2.295.2` reported experimentation enabled, and the stack stopped with its volume preserved. The day-zero ledger also records warehouse setup. I0's integrated stack rerun and successful SDK event delivery are pending. | **Partially evidenced; acceptance incomplete** |
| 04. Flagsmith Agent Skills | Independent skill workflow, safe inspection, explicit approval, verified sandbox mutation/rollback, and actual token-count comparison | The ledger records a Flagsmith CLI v2.0.0 download and checksum check. Authentication, flag operations, rollback and token benchmark are not recorded. | **Not demonstrated** |

The staging assignment and synthetic conversions are upstream integration observations, not task outcomes. Do not present assignment counts as a winning result or imply that missing exposures/results were successful.

## Operator readiness checklist

- [ ] Clean-clone setup starts the integrated stack with the documented commands; I0's first Compose attempt did not start containers, and W1's committed process-config fix still needs integrated runtime verification.
- [ ] Pinned versions, resource needs, bootstrap steps, ports and non-destructive cleanup are documented and checked.
- [ ] `make doctor`, `make smoke` and the deterministic test, lint and typecheck targets report their actual results.
- [ ] Staging Flagsmith state, SDK event persistence and native result status are read back from the sandbox.
- [ ] Live LLM benchmark has explicit operator budget approval; provider, model, sample size and observed token/cost fields are recorded without secrets.
- [ ] Inspector proposal, approval, audit, mutation and readback are captured from a disposable production-named sandbox; rollback is a separately approved operation.
- [ ] The standalone skill benchmark contains real baseline/treatment transcripts and token measurements, or clearly records why it could not run.
- [ ] README, license, third-party notices and lockfiles are present. No credentials or private data appear in repository history or evidence.
- [ ] A short video shows the working product flow and links to the supporting reports. Repository and video permissions are checked while logged out.
- [ ] The team has 1–4 registered members, every member is registered, and one project is submitted with the selected tracks.
- [ ] Submission portal and selected tracks are confirmed against the official rules. Submit before **2026-11-29 20:00 IST**.

Until each relevant item is supported by evidence, leave it unchecked and describe the blocker. Do not substitute fixtures, synthetic conversion calls, mock UI data or planned behavior for acceptance evidence.

## Target demo storyboard (2–3 minutes)

This is a recording plan, not a demo artifact. Record it only after the corresponding evidence exists. Show the real local stack and actual IDs/counts; redact credentials and stop if an upstream result is pending or inconsistent.

| Time | Show | Evidence gate |
|---|---|---|
| 0:00–0:15 | The problem: agent behavior changes need versioned releases and measured evidence. | Keep the setup concise; no unverified product claims. |
| 0:15–0:40 | Register an agent, compare two immutable releases and show the SDK resolving a pinned release. | Release IDs/digests and same-code runtime path are verified. |
| 0:40–1:15 | Show the staging experiment, real agent runs and actual outcome/native result status. | Persisted native exposures and conversions match the run identities. If results are pending, say so and do not name a winner. |
| 1:15–1:45 | Ask the Inspector for a rollout proposal; review policy checks and exact change, approve as operator, then show upstream readback and audit. | Proposal hash, fresh preconditions, human action and actual state readback are recorded. |
| 1:45–2:10 | Verify the canary using sample identity evaluations; show an independently approved rollback if time permits. | Use a disposable sandbox and a separate approved rollback proposal. |
| 2:10–2:40 | Show the self-hosted setup and standalone CLI skill token comparison, then state one limitation. | Setup, rollback and token counts come from real runs and saved evidence. |

## Evidence locations

| Artifact | Expected location | Current status |
|---|---|---|
| Tested Flagsmith versions, calls, state and limitations | [Flagsmith ledger](flagsmith-contract.md) | Contains day-zero sandbox observations; product acceptance gaps remain. |
| Experiment methodology, actual runs and sanitized raw evidence | `experiments/reports/` | Not yet evidenced by integration. |
| Standalone skill token logs and verification | `benchmarks/skill/results/` | Not yet evidenced by integration. |
| Product demo recording | Link from the project README/submission | No completed recording is reported. |

The [`SPEC.md` submission section](../SPEC.md#164-submission-artifacts) lists the required artifacts. Update this page only when an owner supplies reproducible evidence and the lead confirms its integration status.
