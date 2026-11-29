# Decisions

Record consequential decisions with date, status, context, choice, reason and consequences. Link source evidence; mark assumptions and superseded choices explicitly. Do not retroactively invent alternatives or rationales.

## 2026-11-28: Prioritize the end-to-end P0 slice

Status: accepted product direction. Context: four product capabilities and limited time. Choice: one connected release and experimentation workflow before secondary features. Reason: demonstrable real outcomes and safe releases matter more than feature count. Consequence: P1 waits until P0 works. Source: [SPEC §§2–3](../SPEC.md).

## 2026-11-28: Flagsmith owns online assignment

Status: accepted contract. Choice: use native Flagsmith identity evaluation, experiment state and events; keep Heimdall releases immutable and pin configuration per run. Reason: native experiment evidence and release provenance must reflect actual upstream state. Consequence: no local online bucketing, and offline runs emit no native events. Source: [SPEC §§4.1, 7–9](../SPEC.md).

## 2026-11-28: Human-approved, verified mutations

Status: accepted contract. Choice: approve exact proposal/hash and recheck policy and state before mutation; read back and audit; rollback is a separate approved operation. Reason: prevent stale or autonomous release changes. Consequence: the staging experiment proposal was approved and executed; recovery, production canary and rollback still require separate approvals. Source: [SPEC §10](../SPEC.md) and [Flagsmith ledger](flagsmith-contract.md).

## 2026-11-28: Isolate worker ownership

Status: accepted coordination approach. Choice: dedicated worktrees and exclusive ownership; lead owns contracts and shared docs. Reason: parallel work must not silently conflict on shared interfaces. Consequence: workers report shared-doc changes to lead. Source: [worker handoff](briefs/README.md).

## 2026-11-28: Test a pinned Flagsmith image in a disposable sandbox

Status: pinned and verified for a Flagsmith-only scratch stack and I0's process-config full `make up`; smoke and successful SDK event delivery remain unverified. Choice: use release `2.295.2` by digest with SDK `6.7.0` and CLI `v2.0.0`. Reason: reproduce the upstream day-zero workflow without relying on moving `latest` tags. Consequence: W1's scratch stack completed migration and reported experimentation enabled, then stopped without deleting its volume. I0's run at `4390ecd` verified both migrations and DB/Flagsmith/API/web/worker health. Smoke exited 2 after health checks because Flagsmith keys were not configured, and no SDK events or upstream writes occurred. Q1 verified clean-clone up/E2E/down at `2f855c0`, preserving volumes; process-only secrets were discarded, so restartability was not established. Source: [verification ledger](flagsmith-contract.md) and W1/I0/Q1 owner handoffs.

## 2026-11-29: Reconcile interrupted operations without replay

Status: accepted and implemented in W2G. Choice: serialize approvals with fresh policy revalidation before mutation; reconcile an orphaned `executing` operation only through an operator-only route that performs one fresh readback, records audit, and does not retry or mutate upstream. Reason: avoid a policy race and leave crash-interrupted operations inspectable without guessing whether a mutation occurred. Consequence: restore/rollback remains a separate exact-hash proposal and approval. W2G focused tests (21), Ruff, PostgreSQL contention check and I0 integrated backend suite (68) passed; no live mutation or rollback ran. Source: [API contract](../contracts/api.md), W2G handoff and I0 receipt.

## 2026-11-28: Separate native assignment from exposure

Status: accepted and implemented in the SDK; live event delivery remains unverified. Choice: evaluate the Flagsmith identity to learn its assignment, fetch and validate the assigned release manifest, and only then record an exposure. Record a conversion only after a successful task, using the same raw identity and native experiment metadata. Reason: an invalid, unavailable or unverified release must not create an exposure for a run that never used it. Consequence: assignment and exposure are separate states; `flush_events()` still does not acknowledge individual delivery. Source: W4 SDK owner handoff; [pinned SDK implementation](https://github.com/Flagsmith/flagsmith-python-client/blob/v6.7.0/flagsmith/flagsmith.py), [event processor](https://github.com/Flagsmith/flagsmith-python-client/blob/v6.7.0/flagsmith/analytics.py); implementation paths `packages/sdk/src/heimdall/client.py` and `packages/sdk/src/heimdall/flagsmith_adapter.py`.

## 2026-11-28: Keep local and native experiment identities distinct

Status: accepted contract and implemented mapping. Choice: use the local Heimdall experiment UUID in descriptors and run records; preserve the Flagsmith experiment ID as a separate positive integer in phase-two SDK input and run telemetry, represented as a decimal string in the public descriptor. Map Flagsmith variant `control` to Heimdall's control release; map only exact verified treatment option keys to treatment releases. Reason: Flagsmith supplies an implicit reserved control variant, while Heimdall owns release identity and its own experiment records. Consequence: do not treat `control` as a native multivariate option, and never compare or substitute local UUIDs for native IDs. Source: W2/F0/W4 owner handoffs, `contracts/api.md`, `backend/app/api/runtime.py`, `backend/app/schemas.py`; [Flagsmith control constant](https://github.com/Flagsmith/flagsmith/blob/5369ece3ff3aefbd021d2496f82a7ce0e9cd04d6/api/features/constants.py), [reserved option validation](https://github.com/Flagsmith/flagsmith/blob/5369ece3ff3aefbd021d2496f82a7ce0e9cd04d6/api/features/multivariate/serializers.py), [pinned evaluator](https://github.com/Flagsmith/flagsmith-engine/blob/v11.1.2/flag_engine/segments/evaluator.py).

## 2026-11-28: Use Gemini native token counting as a provisional input estimate

Status: accepted provisional approach; strict total-token enforcement remains unresolved and no live benchmark is authorized. Choice: call Gemini `countTokens` with the same model, contents, system instruction and function declarations as generation; record its response as `preflight_input_tokens_estimate`, cap generated output to the remaining requested budget, then inspect actual generation usage and reject/report any total overrun. Reason: use the selected provider's native counter without adding a proxy. Consequence: `countTokens` estimates input only, so it cannot prove a strict total ceiling before a call; no numeric benchmark estimate or live result is recorded. Do not run under the strict 200k-token proposal until the total-cap contract is resolved and authorized. Sources: [CountTokens API](https://aistudio.google.com/api-reference/tokens/count-tokens), [token guide](https://ai.google.dev/gemini-api/docs/generate-content/tokens), [generation usage fields](https://ai.google.dev/api/generate-content), [thinking token limits](https://ai.google.dev/gemini-api/docs/generate-content/thinking), W4P provider owner handoff.
