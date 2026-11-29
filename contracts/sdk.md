# Python SDK contract

Import `heimdall.Client`. The constructor accepts `base_url`, `runtime_token`, `flagsmith_api_url`, `flagsmith_environment_key`, and `flagsmith_events_url`. Operator tokens and raw identity values never enter Heimdall request bodies.

```python
with client.run(
    agent="support-agent",
    environment="staging",
    identity="synthetic-user-001",
    mode="online",
) as run:
    cfg = run.config
    run.record_tool("lookup_order", duration_ms=25, status="success", sanitized_metadata={})
    run.finish(success=True, input_tokens=100, output_tokens=40)
```

`client.run(agent, environment, identity, mode="online", release_id=None, telemetry_sink=None)` pins one validated release for the run. Online mode uses the scoped descriptor and the caller's actual Flagsmith identity. Offline and preview require an explicit `release_id`, fetch it through the scoped runtime API, and make no Flagsmith calls or native events. Offline ingests one completed/failed run on context exit; preview only pins the config and ingests no run row.

Runtime resolution is two-stage: fetch the descriptor, evaluate the actual identity without exposure, then POST `{agent_slug,environment,evaluated_release_id,assignment_source}` to validate the observed release. For `assignment_source="experiment"`, include the non-null observed `variant_key` (literal `control` on the synthesized control arm) and raw native integer `flagsmith_experiment_id`; `regular` allows stable or verified deployed canary, while `fallback` must be stable. Online assignment always belongs to Flagsmith. For a verified experiment, compare `str(flag.experiment.id)` to the descriptor's canonical string ID, confirm `flag.experiment.in_experiment`, map the observed variant key to a release UUID, and confirm the flag value is that UUID before execution. The descriptor maps the synthesized `control` key to the verified control/stable release; custom variation keys map only to readback-verified treatment releases. At the execution boundary record the exposure using the same identity and variant key. Record a conversion only on deterministic success, using the descriptor's occurrence `metric_key` and same identity. `flagsmith_experiment_id` is the decimal string form of the upstream ID; `metric_key` is the event name from the occurrence metric definition. Fallback uses only an explicitly configured, validated stable release and emits no native experiment events.

Assignment source is `experiment|regular|offline|fallback`. Keep observable `flag_value` and `variant_key` in `assignment` only when actually available. `assignment.experiment_id` is the local Heimdall UUID; `assignment.flagsmith_experiment_id` is the observed native positive integer when available. Descriptor `experiment.flagsmith_experiment_id` is the canonical decimal string. An unknown mapping fails closed unless explicit stable fallback is configured. `assignment` returned by phase 2 has `source` and `release_id`; `experiment` metadata is null unless W2 has freshly verified a running native experiment and its variation map.

`run.config` contains the immutable manifest and digest. Reject unknown manifest fields, wrong-agent releases, malformed digests, and digest mismatches. Release digest bytes are the normalized Python wire manifest serialized with sorted keys, compact separators, `ensure_ascii=False`, and `allow_nan=False`; see `api.md` and `fixtures/release-digest.json` for the exact algorithm and vector.

`run.record_tool(name, duration_ms, status, sanitized_metadata)` adds one bounded `tool_completed` trace event with a monotonic per-run sequence. `status` is `success|error|timeout`. Payload has `{name,duration_ms,status,metadata}`; the server adds the timestamp. Trace data is JSON-sanitized and capped by the API contract. Do not include raw prompts, credentials, PII, or hidden reasoning.

`run.finish(success, input_tokens=None, output_tokens=None)` records the caller's observed outcome and usage. A finished run has `status=completed` and boolean success, including `success=false` for a scored incorrect answer. Leaving the context without `finish`, or raising before finish, submits `status=failed`, `success=null`, and a generic error code; the raw exception is not sent. Unknown token counts/cost remain null.

For normal external use, one sanitized run payload is sent to `POST /runtime/runs` at context exit with `Authorization: Bearer <runtime_token>` and `Idempotency-Key: <client_run_id>`. `client_run_id` is a UUID4 generated once at run creation and reused on exact retries. Delivery errors are surfaced; default behavior does not crash an external application unless fail-closed is configured.

For W5 benchmark runs, `telemetry_sink(payload)` replaces that HTTP submission. W5 enriches the payload with job, experiment, task, evaluation, pair and arm context and calls W2's `persist_worker_run` once. This is the sole writer for benchmark run rows; the SDK still sends native Flagsmith events online. Do not send the same run through both paths.

Flagsmith exposures/conversions are buffered. `client.flush()` flushes Flagsmith events, surfaces observed delivery failures, and does not promise exactly-once delivery or acknowledgement. Track event attempts/delivery state separately from native results. Offline and preview emit no native events; fallback is not part of native cohort analysis. Do not infer successful delivery from a flush call alone.
