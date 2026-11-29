# Learnings

Record dated, reusable observations with evidence, scope and implications. Separate verified results from documentation claims; link detailed logs rather than copying secrets.

## 2026-11-28

- Upstream Flagsmith release `v2.295.2` uses container tag `2.295.2`, not `v2.295.2`; image OCI revision matched the release source. See [sandbox evidence](flagsmith-contract.md).
- The isolated instance reported experimentation enabled, migrations completed and both named warehouse connections connected. This does not prove SDK event delivery or native results. See [sandbox evidence](flagsmith-contract.md).
- Flagsmith Python SDK `6.7.0` separates identity evaluation from exposure recording. `get_experiment_flag()` requires events enabled and queues an exposure only for an existing, enabled flag enrolled in a running experiment with a variant. `flush_events()` has no per-event delivery acknowledgement. The implementation uses the same identity for evaluation, exposure and conversion after the manifest is validated; tests are not live delivery evidence. See the [pinned SDK source](https://github.com/Flagsmith/flagsmith-python-client/blob/v6.7.0/flagsmith/flagsmith.py), [event processor source](https://github.com/Flagsmith/flagsmith-python-client/blob/v6.7.0/flagsmith/analytics.py), and owner implementation paths `packages/sdk/src/heimdall/client.py` and `packages/sdk/src/heimdall/flagsmith_adapter.py`.
- Inspector's CPA adapter uses a UTF-8 byte estimate plus framing reserve, not the provider's tokenizer; it requires response usage and checks the aggregate after the call. Owner-reported tests used fake transport only, so no live provider behavior or strict pre-call token guarantee is established. See owner handoff through `0a1b1e6`.

## 2026-11-29

- I0 verified process-config `make up` at `4390ecd`, including both migrations, DB/Flagsmith/API/web/worker health and the database upgrade to `0002_bench_snap_usage`. Smoke reached health checks then exited 2 because manual Flagsmith settings were absent; no events or model calls were made. I0's final `make test`, lint, typecheck and web build passed; backend reported 68 tests and support-agent 21 tests.
- Q1 clean-clone `make up`, E2E and fixed `make down` passed at `2f855c0`. E2E checked auth and invalid-manifest errors, immutable release routes, readbacks and a nonempty diff using a synthetic agent and two releases; it wrote no Flagsmith state or called a provider. The logged-out page showed no fixture banner. `make down` removed project containers and preserved both volumes. Process-only secrets were discarded, so the retained QA volumes are not confirmed restart-ready; Q1 predates the W2G merge.
- W1's process-config fix uses explicitly exported settings without automatic `.env` loading. The initial `make down` left app-profile services; W1's fix merged and Q1 verified the cleanup. W2G's policy-race/orphan-execution fixes passed focused backend tests, PostgreSQL two-session contention with fake Flagsmith, and I0's integrated backend suite. No live mutation, Flagsmith event, or provider call was made.

## Staging experiment, 2026-11-28

- Upstream Flagsmith `2.295.2` uses `created` for the startable experiment state; Heimdall's proposed local state is `draft`. Explicitly map them.
- Forty identity evaluations produced 21 candidate and 19 control assignments; a read-only aggregate found 39 synthetic conversions and zero exposures. Buffer warnings show that some events were evicted, but do not identify their event types or prove an exposure was queued. The spike script is unavailable, so do not attribute the missing exposures to buffer drops. Use verified event counts, not `flush_events()` alone, as delivery evidence. See the [staging ledger](flagsmith-contract.md).

## Native assignment mapping, 2026-11-28

- In Flagsmith `2.295.2`, the experiment control variant is the evaluator's literal `control`; it is not a multivariate option, and the upstream serializer reserves that key. Heimdall maps it to the local control release. Only verified treatment option keys map to treatment releases. Sources: [Flagsmith constants](https://github.com/Flagsmith/flagsmith/blob/5369ece3ff3aefbd021d2496f82a7ce0e9cd04d6/api/features/constants.py), [reserved option validation](https://github.com/Flagsmith/flagsmith/blob/5369ece3ff3aefbd021d2496f82a7ce0e9cd04d6/api/features/multivariate/serializers.py), [pinned evaluator](https://github.com/Flagsmith/flagsmith-engine/blob/v11.1.2/flag_engine/segments/evaluator.py). F0 and W2 owner handoffs confirm the runtime mapping in `backend/app/api/runtime.py`.
- Keep local and native experiment IDs separate: Heimdall's local ID is a UUID; Flagsmith's native ID is a positive integer. The descriptor serializes the native ID as a decimal string, while phase-two requests and run telemetry retain the native integer; SDK event metadata uses the native integer. W2 contract/runtime and W4 SDK owner handoffs confirm this shape; see `contracts/api.md`, `backend/app/schemas.py` and `packages/sdk/src/heimdall/client.py`.

## Gemini token preflight, 2026-11-28

- Google `countTokens` estimates input tokens only. A preflight can send the same model, conversation contents, system instruction and function declarations as generation, then record the returned count as `preflight_input_tokens_estimate`. Post-generation `usageMetadata` reports input, tool-use prompt, thoughts, output and total counts. A generation output cap can limit generated tokens, but input-only preflight is not a strict total-token guarantee. No numeric benchmark estimate or live benchmark result is recorded; the strict total cap remains unresolved. Sources: [CountTokens API](https://aistudio.google.com/api-reference/tokens/count-tokens), [token guide](https://ai.google.dev/gemini-api/docs/generate-content/tokens), [generation usage fields](https://ai.google.dev/api/generate-content), [thinking token limits](https://ai.google.dev/gemini-api/docs/generate-content/thinking). Provider owner handoff, 2026-11-28.

## Local runtime and upstream readback, 2026-11-29

- Web tests need Node.js 22.15 or newer. `undici@8.13.1` (via jsdom) calls `zlib.createZstdDecompress` at import; on Node 22.13.1 three vitest workers fail to start while the remaining tests still report passed, so check the exit code, not the pass count. Verified: `make test` exits 0 on Node 24.14.1.
- The Next.js server in the web container sees its bind address as the request URL, so a strict URL-origin comparison rejects same-origin sign-in. Compare the `Origin` header against the `Host` header as well (`8dd9f1b`).
- Flagsmith `2.295.2` readback differs from create input: experiment `metrics[].metric` is an integer id, an untargeted audience is `{"match":"any","segments":[]}`, and on Core projects `num_identity_overrides` is `null` when zero. Details in the [ledger](flagsmith-contract.md).

## Packaged benchmark worker, 2026-11-29

- The worker imports the checkout's SDK source through PYTHONPATH. That alone does not install its Flagsmith dependency into the backend environment. Verify the import in the production image as well as deterministic SDK tests.
- Online assignments contain UUID objects from SDK models, while the runs column stores JSON. Persist the validated JSON-mode assignment already used for request hashing. An isolated regression test reproduced the raw UUID failing at INSERT and verified that replay with the equivalent string UUID remains idempotent.
