# Benchmark contract

W2 owns persisted jobs, migrations, leases, cancellation and run persistence. W5 owns dataset loading, deterministic tools/evaluation, and report calculation. W4 owns the runtime client and SDK-to-worker telemetry sink. W5 never writes backend tables or migrations.

## Job request and lifecycle

`POST /experiments/{id}/jobs` body is `fixtures/job-request.json`:

```json
{"mode":"offline","limit":5,"concurrency":1,"max_total_tokens":20000,"max_provider_calls":40,"max_cost_usd":null,"seed":42,"confirm_live":true}
```

`mode` is `offline|online`; `limit` is positive, concurrency is 1–8, `max_total_tokens` and `max_provider_calls` are positive hard job ceilings, `max_cost_usd` is nullable and only enforceable when pricing is known, and seed controls deterministic task order. `confirm_live:true` is required for each new job, and the backend also requires `HEIMDALL_BENCHMARK_ENABLED=true`; otherwise creation fails closed. This acknowledges live provider use, including offline jobs. Jobs do not execute automatically on API startup. `max_provider_calls` is required for new requests. W2 may derive a legacy queued job's missing call ceiling as planned attempts times the lower of both release `harness.max_steps`; fail closed if that bound is invalid. Divide the ceiling across planned attempts and clamp each attempt to its manifest step limit. This configured cap is not a measured call count.

The path supplies experiment ID. W2 snapshots immutable job inputs: job/experiment IDs, mode/limits, agent/environment, both releases with manifest and digest, and dataset checksum/generator provenance plus tasks `{id,task_id,category,input,expected,tool_fixtures,required_tools}`. Dataset `id` is the stable external string; `task_id` is the stored UUID FK. W5 pairs offline runs by external `id`, while persistence stores UUID `task_id`; reports may show the external ID as a sanitized pairing label. Expected data is available to the evaluator only; never pass it into model or tool inputs.

Online requires an upstream native experiment in `running` state. Each identity is unique, one task is scored per identity, and only actual Flagsmith assignment is used. Expose at task execution; conversion only on deterministic success. Failed, timed-out and invalid-output executions remain in the denominator. Do not send events for fallbacks. Offline runs both immutable releases for each held-out task in deterministic shuffled order and emits no Flagsmith calls/events. Do not combine offline and online results.

The API response/status fixture is `fixtures/job-response.json`. Job states are `queued|running|completed|failed|cancelled`. `progress.attempted` counts dispatched executions; `progress.completed` is persisted run rows, including failed attempts. `progress.total` is `2 * limit` offline and `limit` online. A partial budget/outage/cancel result is incomplete with a reason, not a completed full sample.

## Worker and persistence seam

W5 exports `make_run_job(runtime) -> run_job(job_id, job_spec, persist_run, report_progress, is_cancelled)`. `job_spec` is the immutable W2 snapshot, not arbitrary client input. `persist_run` is a W2-owned callback that validates job/experiment/task/agent/environment/release/hash bindings, writes one run row idempotently by `client_run_id`, and returns the persisted ID. `report_progress(completed,total,attempted)` reports persisted `completed` and dispatched `attempted` separately. Cancellation is cooperative.

For each attempt, W5 uses `SupportAgentRuntime.open_run(agent_slug,environment,identity,mode,release_id=None,client_run_id=None,telemetry_sink=None)`. Offline supplies each release ID explicitly. Online supplies a new synthetic identity and no arm/release override. W5 supplies a stable UUID5 `client_run_id` derived from job, external task, mode and arm; non-benchmark SDK callers use a UUID4. The SDK emits one sanitized payload to the provided `telemetry_sink`; it does not also call public `/runtime/runs`. W5 adds `job_id`, `experiment_id`, UUID `task_id`, evaluation, known cost, and offline external `id` as `pair_id` plus `arm`, then calls `persist_run` exactly once. A failed startup before assignment is persisted internally as `status=failed`, `success=null`, `assignment.source=unassigned`, and null release/hash; public SDK ingestion cannot use this exception. Native online Flagsmith events remain in the SDK. Never write a duplicate runtime row.

Exact retries of the same persistence payload are idempotent. Do not re-execute a provider task or replay native events after ambiguous delivery or an expired lease; mark the job incomplete and reconcile using persisted evidence.

## Report shape and meanings

`GET /experiments/{id}/results?job_id={uuid}` selects one job belonging to the experiment. It returns `fixtures/experiment-results.json`; top-level `status` mirrors the selected job lifecycle. The report records configured limits separately from measured outcomes. `sample` is `{planned,attempted,persisted,excluded:{fallback,unmapped,aborted},incomplete_reason}`; `planned=limit` tasks/identities, while attempts/persisted count run executions. Job progress uses `completed` for persisted attempts. Exclusion counts are mutually exclusive persisted rows. Online `persisted = sum(arms.*.n) + sum(excluded.*)`; offline exclusions are zero and arm counts sum to persisted.

Each arm contains `n`, `successes`, `failures`, `success_rate`, `wilson_95`, `latency_ms:{mean,p95}`, `tokens:{input_total,output_total,total,unknown_runs}`, `provider_calls_total`, `unknown_provider_call_runs`, `provider_http_requests_total`, `unknown_provider_http_request_runs`, `preflight_input_tokens_estimate:{total,unknown_runs}`, `cost_usd:{total,cost_per_success,unknown_runs}`, and `failure_categories`. Offline `n` counts every persisted attempt for the release, including failed/timeouts. Online `n` counts persisted runs with observed `assignment.source=experiment` mapped to that arm, including failed executions; fallback/unmapped attempts are reported separately and excluded. `success_rate=successes/n`; it is null when `n=0`. Rate and Wilson bounds use proportions `[0,1]`.

`limits` preserves configured `max_total_tokens`, `max_provider_calls`, and `max_cost_usd`; configured ceilings are not actual usage. `provider_calls_total` counts actual completed model generations; `provider_http_requests_total` counts actual provider requests, including preflight `countTokens` and generation calls. Each total is null if any run in that arm lacks its count; the matching unknown-run field records how many. Preflight input-token estimates are labeled and never added to actual `tokens.input_total`. Token/cost unknowns are handled the same way. Unknown cost is null, never zero.

`comparison.method` is `paired_bootstrap_95` offline or `descriptive_wilson` online. Offline pairs are per task; online samples are independent observed assignments. `success_delta_pp` and `interval_95` are percentage points. `paired_n` is null online. No significance or superiority claim follows from a descriptive interval or small sample.

`native` contains `results_status` (`not_applicable|pending|available|error|unavailable`), nullable `result_snapshot` (real sanitized upstream data only), `event_delivery_status` (`not_applicable|pending|error|unavailable`), `assignment_counts_by_arm`, `event_attempts:{exposures,conversions}`, `acknowledged:{exposures,conversions}`, and `discrepancies`. Offline status is not applicable, with zero events. Online attempts are SDK-observed event calls, not upstream acknowledgements. Acknowledgements stay null unless the SDK exposes them. Native results stay pending until actual upstream readback; discrepancies are null until both sides can be compared. Fallback, aborted and unmapped counts are separate from native arms.

The report also includes dataset/release provenance and limitations. Null measurements remain unknown; incomplete jobs keep their reason and actual persisted runs. Do not invent costs, token counts, provider calls, native results, or traces.
