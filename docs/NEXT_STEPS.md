# Next steps

Last updated: 2026-11-28. This is a dated status snapshot, not proof of completion. See the [Flagsmith ledger](flagsmith-contract.md), [decisions](DECISIONS.md), [learnings](LEARNINGS.md) and [worker briefs](briefs/README.md).

## Verified progress

- W1 verified an isolated Flagsmith-only scratch stack: migration exited 0, Flagsmith `2.295.2` returned HTTP 200 with experimentation enabled, then the stack was stopped without deleting its volume. This did not include the Heimdall app.
- The staging Flagsmith experiment was started after approval. Forty synthetic identities assigned 21 candidate and 19 control. A read-only aggregate found 39 synthetic conversions and zero exposures; the last native result read was empty. Buffer warnings show some eviction but do not prove an exposure was queued or dropped. No agent task outcomes were measured. See the [ledger](flagsmith-contract.md).
- I0 has integrated the W1 commands and Compose changes; the latest observed integration tip is `938ab6a`. The first Compose attempt stopped before containers started because Compose 5.6.1 treated the absent optional `infrastructure/flagsmith/flagsmith.env` as required. W1 committed the fix at `1190be4`; its process-mode config render and static checks pass, but no full Heimdall stack was started. I0 has not reported a successful rerun. Full-stack startup, migrations, Flagsmith/API/web health and integrated smoke remain unverified.
- W4 implemented assignment-before-exposure: resolve and validate the selected release, then enqueue exposure and later conversion with the same identity. SDK tests do not prove live Flagsmith event delivery. Native control uses `control`; local Heimdall and upstream Flagsmith experiment IDs remain distinct. See [decisions](DECISIONS.md).

## Next actions

1. Have I0 rerun the integrated stack with W1's committed Compose fix. Record the final commit and exact commands/exit statuses, migration results, Flagsmith version/experimentation readback, API/web health, smoke result, and `make down` volume behavior. Keep the pre-start Compose failure above in the record. README documents the W1 setup flow; update it if I0's verified workflow differs.
2. After I0 reports, run the clean-clone acceptance workflow and the integrated deterministic checks, lint, typecheck and disposable E2E. Record exact results; do not treat owner-reported unit tests as a full-stack check.
3. Track 01: the recovery proposal is **not approved**. Do not send another event cohort until the exact proposal/hash receives approval and fresh state is checked. If approved, verify persisted exposures from a new synthetic cohort before sending conversions, then check native results. No live LLM benchmark has been approved; Gemini's preflight is input-only and the strict total-token cap is unresolved.
4. Track 02: keep Inspector read/propose separate from approval. Use a disposable production-named sandbox and an exact approved proposal before testing a real mutation/readback. Production canary and rollback each require separate approval; neither is approved or evidenced.
5. Track 03: after I0 stack verification, prove the app's SDK assignment and persisted event path against self-hosted Flagsmith. The W1 scratch check covered Flagsmith only; the staging run still has zero recorded exposures.
6. Track 04: no live CLI authentication, mutation/rollback, or token benchmark is approved or evidenced. Do not replace real token logs with fixture or estimated counts.
7. Capture the short demo only after the shown flows have matching evidence. Keep every unresolved outcome and limitation visible.

## Track evidence gaps

| Track | Evidence on record | Missing acceptance evidence |
|---|---|---|
| 01 — Test Something Real | Staging experiment and synthetic assignments; 39 synthetic conversions, zero exposures, empty native results. | Persisted native exposures and conversions tied to successful agent runs, actual task outcomes, native result status and approved recovery cohort. No winner can be claimed. |
| 02 — AI Agents and Feature Flags | Backend/Inspector foundations through owner-reported commit `0a1b1e6`; owner reports 29 focused tests and Ruff checks passed. CPA adapter tests used fakes; no live provider request was made. The staging setup was not an Inspector operation. | Integrated read/proposal, exact hash and policy checks, explicit human approval, real upstream mutation/readback, audit and separately approved rollback. |
| 03 — Build on Open Source Flagsmith | W1 Flagsmith-only scratch stack verified; SDK implementation and tests exist in owner worktrees. | I0 full-stack launch/smoke receipt, reproducible self-hosted setup, integrated SDK assignment and persisted exposure/conversion path. |
| 04 — Flagsmith Agent Skills | CLI v2.0.0 download/checksum recorded; fixture/fake-CLI checks reported by owner. | Real authenticated CLI workflow in a disposable sandbox, approved mutation/rollback, and actual baseline/treatment token measurements. |

No live LLM benchmark, day-zero recovery cohort, production canary/rollback, or live skill benchmark has current authorization or evidence. Provider preflight calls are separate from an experiment and must not be reported as benchmark results.
