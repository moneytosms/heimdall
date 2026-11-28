# Heimdall — MVP Specification

**Experiment. Govern. Release.**

Open-source control plane for AI agent behaviour, powered by Flagsmith.

- Status: approved product direction; implementation specification, not implemented software.
- Target: Toggle Wars, November 26–29, 2026; submission closes November 29 at 20:00 IST.
- Repository: one monorepo, `heimdall`, private during development if desired and public before submission.
- License: MIT for original Heimdall code; preserve upstream notices and licenses.
- Audience: coding agents and the human engineering lead.

## 1. Mission and product boundaries

Heimdall helps engineers treat an AI agent's behavioural configuration as a versioned release artifact. It connects controlled experiments, production configuration releases, evidence, and lightweight governance in one lifecycle. An existing agent stays in its own application; Heimdall does not host or deploy its code.

The developer registers an agent, creates immutable releases, runs an offline evaluation and a native Flagsmith A/B experiment, reviews evidence, approves a staged production release and can roll it back. A built-in support-agent runner makes the same workflow runnable without an external integration. A small on-demand Release Inspector investigates evidence and prepares flag changes; it is not an autonomous optimizer.

### 1.1 Four product pillars

| Pillar | MVP outcome |
|---|---|
| Release engineering | Immutable manifests, diff, environment mapping, traffic allocation, promotion, rollback |
| Experimentation | JSONL datasets, paired offline evaluations, real online-style Flagsmith experiment, metrics and failure comparison |
| Governance | Deterministic policy checks, explicit approval, constrained mutations, audit history |
| Explainability | Assignment provenance, observable execution events, metric-backed decision reports, reasons for policy failures |

### 1.2 Non-goals

No agent hosting, general orchestration framework, model proxy, autonomous prompt optimization, recursive self-improvement, full observability platform, Kubernetes, Redis, multi-tenancy, enterprise RBAC, billing, SSO or visual workflow editor. No claims of explaining internal model reasoning. No invented experimental outcomes, token metrics or integrations. No arbitrary execution of externally supplied code, scripts or tools. Do not fork Flagsmith just to change branding.

## 2. Hackathon acceptance targets

One project may enter multiple tracks. Use Flagsmith as an indispensable control plane, not as a decorative toggle. Each human team member must register; team size is 1–4. AI assistance is permitted but the submitter must be able to explain the result. Publish the repository, setup instructions, Flagsmith integration explanation and a short working demo before the deadline. The public rules do not say it must remain public during development; the authenticated submission portal has not been inspected. Do not assume multiple prizes can be won.

| Track | Prize | Heimdall deliverable / proof |
|---|---|---|
| 01: Test Something Real | $2,000 | Native Flagsmith experiment assigns two releases; real LLM executions produce measured outcomes; native exposures, conversions and results; documented limitations |
| 02: AI Agents and Feature Flags | $1,000 | Release Inspector reads Flagsmith state and prepares a real operation; human approves; actual CLI/API mutation, verification, audit; compare manual steps and observed execution time |
| 03: Build on Open Source Flagsmith | PS5 + GTA 6 bundle | Self-hosted Flagsmith via Compose, portable Python SDK, runnable support example and clear setup |
| 04: Flagsmith Agent Skills | $500 | Standalone CLI-based skill executes a complete guarded release job; compact tool outputs, real token count, verified outcome and approval safety |

Judging: meaningful Flagsmith use, impact, creativity, and clear demo. Prioritize one complete experiment and a complete release loop over feature count. See section 17 for official references.

## 3. Scope and implementation gates

P0 means necessary for the four-track vertical slice; P1 means add only after the slice works; P2 means post-hackathon. If short on time, reduce UI and secondary features, not core integrity.

| Area | P0 | P1 | P2 |
|---|---|---|---|
| Registry/releases | register/list agent, immutable release, compare manifests | clone and richer field editor | Git sync, packaging artifacts |
| Runtime | Python SDK, built-in runner, one approved tool registry | async SDK conveniences | integrations for specific agent frameworks |
| Deployments | staging/production, canary, promote, rollback, verified state | richer segment targeting, kill switch UI | scheduled rollout automation |
| Experiments | fixed two-variant template; dataset import; paired offline and native online-style run | generic experiment builder, custom metric views | optimization engine |
| Governance | fixed configurable policy rules, single-operator approval, audit | exportable decision reports, policy editing | org-wide roles and compliance |
| Explainability | run inspector, release/config attribution, tool results, pass/fail | trace filtering and failure clustering | OpenTelemetry ingestion |
| Release Inspector | tool-calling investigation and guarded rollout proposal | additional diagnostic skills | autonomous optimization |
| Delivery | Compose, SDK example, CLI skill, benchmarks, docs, smoke test | hosted demo behind access control | managed SaaS |

## 4. Architecture and stack

```mermaid
flowchart TD
  UI[Next.js dashboard] --> API[FastAPI control plane]
  API --> DB[(Heimdall PostgreSQL)]
  API --> FS[Self-hosted Flagsmith API]
  API --> W[Bounded benchmark worker]
  API --> I[Release Inspector]
  I --> API
  W --> SDK[Heimdall Python SDK]
  EXT[External agent] --> SDK
  SDK --> API
  SDK --> FS
  W --> LLM[OpenAI-compatible endpoint]
  FS --> FDB[(Flagsmith PostgreSQL / evaluation events)]
  SKILL[Standalone CLI Agent Skill] --> FS
```

- Web: Next.js App Router, TypeScript, Tailwind, shadcn/ui, Recharts, pnpm. Use pinned versions and lockfiles. Reuse compatible MIT-licensed Shadcn Studio blocks after checking their license; record provenance. No premium code unless its license explicitly permits public source distribution. Use Lucide icons. Prefer server-side proxy to API with same origin for UI.
- API: Python 3.12, FastAPI, Pydantic v2, SQLAlchemy 2, Alembic, uv. Use OpenAI Python client with configurable base URL, key and model. No LangChain requirement.
- DB: PostgreSQL, separate databases/roles for Heimdall and Flagsmith even if sharing one local server. Never directly write Flagsmith tables. Native experiment event storage is the local evaluation setup, not a recommended high-volume production warehouse.
- Worker: a single separate worker process using DB-backed jobs, bounded concurrency and explicit cancellation. No additional queue infrastructure. Persist progress. Claim jobs with row locking, set lease/heartbeat, mark interrupted jobs failed or resumable only when idempotent. One worker is enough. Never retry a billed LLM call blindly after uncertain completion.
- SDK: installable package `heimdall-sdk`, import `heimdall`. Python only initially. Flagsmith SDK >=6.3.0 with verified experimentation support. Runtime uses environment-scoped keys only; control-plane admin credentials remain server side.
- Infra: Docker Compose v2, upstream Flagsmith services and migrations, Heimdall web/API/worker/DB, persistent volumes. Verify and pin upstream versions that support experimentation before implementing against them; no moving `latest` tags in final submission.

### 4.1 Source of truth and consistency

Flagsmith owns actual flag state, identity assignment, traffic split and native experiment state/statistics. Heimdall owns immutable releases, desired operation proposals, policies, approval, jobs, enriched runs, and audit logs. Dashboard distinguishes observed vs desired state and last sync time. Never infer a successful deployment solely from an API 2xx. Read back and evaluate sample stable identities. Do not locally randomize online assignment. Do not silently repair upstream drift. Mark drift and require reconciliation/approval.

Keep one multivariate release selector per agent per Flagsmith project, e.g. `heimdall_support_agent_release`. String values are release UUIDs, not full prompts or independently mutable config fields. The flag's default points to a known stable release. Assign candidate via keyed variation. Use distinct Flagsmith environments for experiment/staging and production, with independent flag state. Native experiment starts can lock its environment's flag; do not edit an active experiment's flag or pretend promotion changes production automatically. Finalize/stop the experiment using verified upstream lifecycle APIs; production rollout is a separate explicitly approved operation. Check the observed result and residual overrides. Keep all previously published releases readable for rollback.

## 5. Repository and ownership

```text
heimdall/
├── SPEC.md                       # this file
├── AGENTS.md                     # compact agent operating manual
├── README.md
├── LICENSE
├── THIRD_PARTY_NOTICES.md
├── Makefile
├── compose.yaml
├── .env.example
├── .gitignore
├── apps/web/                     # W3
├── backend/                      # W2: API, DB, policies and operations
│   ├── app/{api,models,services,schemas,integrations}/
│   ├── migrations/
│   ├── tests/
│   ├── pyproject.toml
│   └── uv.lock
├── packages/sdk/                 # W4
│   ├── src/heimdall/
│   ├── tests/
│   └── pyproject.toml
├── examples/support-agent/       # W4
├── experiments/                  # W5: data, eval, worker, reports
│   ├── datasets/
│   ├── harness/
│   ├── reports/
│   └── README.md
├── skills/flagsmith-agent-release/ # W6
│   ├── SKILL.md
│   ├── scripts/
│   └── references/
├── benchmarks/skill/             # W6
├── infrastructure/flagsmith/     # W1
├── scripts/                     # W1 + lead coordination
├── contracts/                   # lead-owned interfaces and fixtures
├── docs/                        # lead + worker docs
└── .github/workflows/ci.yml
```

The lead creates contracts and root Makefile stubs first. Directory ownership is exclusive until integration. Backend owns routes and DB migrations; W5 supplies benchmark runner behind the agreed worker interface, not competing migrations. W2 and W6 agree Inspector tool schemas; W2 owns backend implementation, W6 provides independent skill and benchmark. W1 owns root Compose/scripts after scaffold. W3 must not introduce its own backend or database. The lead merges root config, docs and dependencies.

## 6. Domain model and state machines

### 6.1 Release manifest contract

Use Pydantic strict models and JSON Schema. Unknown fields are rejected. UUIDs and timestamps are generated server side; slug immutable and unique. Canonical JSON is hashed with SHA-256. No secrets in manifests. Prompt and skill content is stored as immutable strings in the release (not mutable references); include content digests, and optional display names. Models are identifiers, endpoint profiles are server-configured references. A manifest specifies desired capabilities, not arbitrary executable code.

```yaml
schema_version: 1
agent_slug: support-agent
model:
  profile: default
  name: configured-model
  temperature: 0.2
  max_output_tokens: 512
system_prompt: "You are a support agent. Use tools when needed. Return the required JSON."
skills:
  - name: refund-workflow
    content: "Inspect the order and policy before proposing a refund."
tools: [lookup_order, lookup_policy]
harness:
  max_steps: 4
  timeout_seconds: 30
  max_total_tokens: 4000
```

Validate lengths, model/profile allowlist, known tool names, unique skills, temperature range accepted by provider, token/step/timeout bounds. Externally registered agents implement these behaviours themselves and attest supported fields/capabilities; SDK does not magically control arbitrary code. Built-in runner enforces them. Provider-specific unsupported settings fail explicitly. Store harness code version in run metadata. Version label is generated sequentially or supplied unique per agent; release identity is UUID. No PATCH/DELETE for published manifests. A change creates a new release. Draft creation may be simplified to immediate immutable creation.

### 6.2 Persistence (logical schema)

Use UUID PKs, UTC timestamps, foreign keys and indexes on agent/environment/date. JSONB for bounded structured data. Store costs as Decimal or numeric, durations as integer ms, token counts nullable (unknown is not zero). Store no raw credentials. All tables require migration and test fixtures.

| Table | Required fields |
|---|---|
| agents | id, slug unique, name, description, supported_capabilities JSON, created_at |
| environments | id, agent_id, name, flagsmith_project_id, environment_key_ref, flag_name, stable_release_id, observed_state JSON, observed_at, revision; unique agent/name |
| releases | id, agent_id, version, manifest JSONB, sha256, change_summary, created_at; unique agent/version |
| datasets | id, name, schema_version, checksum, task_count, source, created_at |
| dataset_tasks | id, dataset_id, external_id, input JSONB, expected JSONB, category; unique dataset/external_id |
| experiments | id, agent_id, environment_id, control_release_id, treatment_release_id, dataset_id, hypothesis, expected_direction (`increase` or `decrease`), status, planned_sample_size, primary_metric, guardrails JSON, flagsmith_experiment_id, flagsmith_metric_id, result_snapshot JSON, created_at |
| jobs | id, experiment_id nullable, mode, status, parameters JSON, progress, lease_until, error, created_at, ended_at |
| runs | id, agent_id, environment_id nullable, experiment_id nullable, job_id nullable, task_id nullable, identity_hash, release_id, release_hash, mode, assignment JSON, status, success nullable, tokens_in/out nullable, cost nullable, latency_ms, error_code, evaluation JSON, created_at |
| trace_events | id, run_id, sequence, type, payload JSON, timestamp; unique run/sequence |
| policies | id, environment_id, revision, rules JSON, created_at |
| operations | id, environment_id, kind, proposal JSON, proposal_hash, expected_revision, policy_revision, snapshot JSON, state, approved_by, approved_at, idempotency_key unique, error, created_at, executed_at |
| audit_events | id, operation_id nullable, agent_id, actor, action, before JSON, after JSON, evidence JSON, timestamp |

Use indexes on runs(experiment_id,release_id), jobs(status,lease_until), audit_events(agent_id,timestamp). Validate referenced release belongs to agent. Use unique client run IDs / idempotency keys to deduplicate retries; track native event delivery separately. Never delete historical releases or audit entries through normal UI. Audit is append-only by API convention, not tamper-proof against DB admins.

State machines:
- Experiment: `draft -> running`; `running -> paused|completed|stopped`; failed on creation/start failure, with upstream ID and reconciliation state preserved. `paused` is distinct from stopped: it stops new native enrollment/exposures but keeps the rollout override. It is not a rollback and does not imply that reactivation is supported; no P0 transition out of `paused` is frozen. `stopped` remains a terminal state for verified finalize behavior. Upstream observed state is authoritative. Completion does not imply a statistically valid winner. See the pinned [Flagsmith experiment metadata](https://github.com/Flagsmith/flagsmith/blob/5369ece3ff3aefbd021d2496f82a7ce0e9cd04d6/api/experimentation/feature_state_metadata.py) behavior.
- Job: queued -> running -> completed/failed/cancelled; progress from actual persisted runs.
- Operation: proposed -> blocked OR approved -> executing -> verified/failed/needs_reconciliation. Rejected and expired terminal states. Reapproval needed when policy, flag state or proposal changes. Serialize mutations per environment.
- Run: started -> completed/failed; failed and timed-out runs remain in denominators under the predeclared evaluation protocol.

## 7. API and SDK contracts

Root `/api/v1`. JSON, snake_case, consistent errors `{ "error": { "code": "...", "message": "...", "details": {} } }`. UUID path params, pagination `limit`/`cursor` where necessary, timestamps ISO 8601 UTC. Generate OpenAPI and checked-in TS types (or a small typed client). Lead freezes request/response fixtures before workers branch. No hidden side effects in GET. 409 for state conflicts, 422 for validation, 403 for policy/auth rejection, 502/503 for upstream failures. Use idempotency keys on mutations and run submission. Bound body sizes and query limits.

| Method / path | Behaviour |
|---|---|
| GET `/health/live`, `/health/ready` (root) | process alive; DB/required migrations ready, dependency status |
| GET/POST `/agents` | list/register agent |
| GET `/agents/{id}` | agent summary, environments, latest releases |
| GET/POST `/agents/{id}/releases` | list/create immutable release |
| GET `/releases/{id}` | retrieve manifest + digest |
| GET `/releases/{id}/diff?against=...` | structured field changes with redaction |
| GET `/agents/{id}/environments` | actual vs desired assignment/config state |
| POST `/agents/{id}/environments` | bind environment to verified Flagsmith project/flag; bootstrap through controlled operation |
| GET/PUT `/environments/{id}/policy` | get/create revision of policy; operator only |
| POST `/environments/{id}/operations` | propose rollout, promotion, rollback or experiment mutation; inspect and validate |
| POST `/operations/{id}/approve` | explicit human approval of exact hash; revalidate and execute via bounded worker or serialized service |
| POST `/operations/{id}/reject` | reject proposal |
| GET `/operations/{id}` | status, checks, before/after evidence |
| GET/POST `/datasets` | list/import validated JSONL or built-in fixture |
| GET/POST `/experiments` | list/create local draft |
| GET `/experiments/{id}` | draft + upstream state + measured results |
| POST `/experiments/{id}/jobs` | start offline or online run job; online requires native experiment running |
| GET `/jobs/{id}`; POST `/jobs/{id}/cancel` | progress / request cooperative cancellation |
| GET `/experiments/{id}/results` | per-arm counts, rates, costs, uncertainty, native result status |
| POST `/runtime/resolve` | non-mutating release resolution with evaluated release ID; see below |
| GET `/runtime/releases/{id}` | immutable manifest retrieval, runtime scoped |
| POST `/runtime/runs` | idempotent telemetry ingest for run and bounded trace events |
| GET `/runs`; GET `/runs/{id}` | operator run list and trace detail |
| GET `/audit` | filter by agent, environment, action |
| POST `/inspector/query` | read-only tool loop, optional proposal ID; never approves |

API shape examples (contract, not implemented):

```json
{"kind":"rollout","candidate_release_id":"<uuid>","percentage":10,"reason":"Canary after successful evaluation"}
```

```json
{"operation_id":"<uuid>","state":"proposed","proposal_hash":"<sha256>","checks":[{"rule":"max_initial_rollout","passed":true,"message":"10% <= 10%"}],"expected_revision":4}
```

Approval body `{ "proposal_hash": "<sha256>", "confirm": true }`; actor comes from server operator auth, not free-form client claims. Native experiment create/start/pause similarly go through proposal, approval and execution; local drafts are safe to edit before start. Pause retains the current rollout override; a separate approved rollback is required to restore the captured allocation. Do not offer resume until upstream support is verified.

### 7.1 SDK

Illustrative interface to freeze before coding:

```python
from heimdall import Client

client = Client(base_url=HEIMDALL_URL, runtime_token=RUNTIME_TOKEN,
                flagsmith_api_url=FLAGSMITH_API_URL,
                flagsmith_environment_key=FLAGSMITH_ENV_KEY,
                flagsmith_events_url=FLAGSMITH_EVENTS_URL)
with client.run(agent="support-agent", environment="production",
                identity="user-123") as run:
    cfg = run.config
    # Your agent executes cfg.model, cfg.system_prompt, cfg.skills and
    # only capabilities that your integration explicitly implements.
    # run.record_tool(name, duration_ms, status, sanitized_metadata)
    run.finish(success=True, input_tokens=100, output_tokens=40)
```

Runtime resolution is two-stage. First POST `{agent_slug, environment}` to `/runtime/resolve` for its scoped descriptor. Evaluate the actual Flagsmith identity with the configured environment key, then POST `{agent_slug, environment, evaluated_release_id, assignment_source}` to validate the observed allocation. For `experiment`, include the observed `variant_key` and native integer `flagsmith_experiment_id`; regular and fallback omit them. The second response includes the same descriptor plus the immutable release and observed assignment. Heimdall never allocates a release. Verify agent ownership and the release digest before pinning one config for the run. See [API contract](contracts/api.md) for exact envelopes.

Flagsmith identity evaluation must not record exposure before the run starts. Python SDK 6.7.0's `get_identity_flags(identity).get_flag(flag_name)` is the non-exposure path. At actual execution, only after the release UUID/digest is valid, require an enabled flag with `experiment.in_experiment` and a variant; then call `track_exposure_event` with that same raw identity, the variant key as event value, and `metadata={"experiment_id": flag.experiment.id}`. This mirrors the pinned SDK's `get_experiment_flag` implementation while delaying exposure until execution; see the official [Run an Experiment guide](https://docs.flagsmith.com/experimentation/run-an-experiment) and [Python SDK v6.7.0 source](https://github.com/Flagsmith/flagsmith-python-client/blob/v6.7.0/flagsmith/flagsmith.py#L2019-L2118). Track the configured conversion event only for deterministic success and with the same identity. Heimdall stores only a hash of the identity. Do not claim exactly-once event delivery: events buffer, and flushing reports delivery, drop or retry state rather than guaranteed receipt. Flush after execution and surface observed delivery status.

Pin the manifest and release digest once per run. Record the digest, observed flag value, environment, and assignment source (`experiment`, `regular`, `fallback`, or `offline`); record a variation key only when the SDK exposes it. Fallback uses a permitted, validated stable release only when explicitly configured; it emits no native experiment events and is excluded from native cohort rates. Online assignment belongs to Flagsmith. Offline selects an explicit release and emits no Flagsmith calls or events. Preview also selects an explicit release, emits no native events, and does not ingest a run row. Refresh assignments for new runs; never use stale cache to claim immediate rollback. Telemetry failure must not kill a normal external app unless configured fail-closed; retry idempotently. Runtime keys are scoped per agent/environment and cannot mutate management state.

Fallback: timeout/missing unknown release/invalid manifest/Flagsmith unavailable => use last known permitted stable release only if explicitly configured and validated; else fail closed. Mark fallback and exclude from native experiment cohort analysis rather than fabricating exposures; report count separately. For ongoing runs preserve pinned release. Refresh flags for each new run (bounded caching allowed with documented TTL). Never use stale cache to pretend rollback is immediate; measure propagation. SDK tracks only actual instrumented success, not guessed from model output. Telemetry failure should not kill a normal external app unless configured fail-closed; surface delivery status and retry idempotently. Runtime keys scoped per agent/environment; no management mutations.

## 8. Flagsmith integration (critical path)

Implement one adapter (`backend/app/integrations/flagsmith.py`) for management, and one SDK wrapper for runtime. Use documented API/CLI only. Store verified request fixtures and upstream versions in `docs/flagsmith-contract.md`. Use API for management operations when simpler; standalone skill MUST use CLI. No MCP dependency. No application-side bucket hashing for online tests.

### 8.1 Day-zero spike (W1 + W2 + W4)

1. Start upstream pinned Docker setup; check `/health/liveness/`, migration completion and `/version/`. Confirm experimentation enabled (`EXPERIMENTATION_ENABLED=true`) and warehouse connected. Use upstream setup guide to create admin, organization, project, staging/experiment and production environments and keys. Idempotent reuse, no deleting existing resources. Upstream initial admin bootstrap and CLI auth are version-sensitive; follow guide, don't invent CLI commands.
2. Create a multivariate flag with baseline release value and a keyed candidate variation (zero ordinary weight initially). Validate actual flag IDs and variant keys. Control key is reserved by experiment API. Confirm one identity sees stable value.
3. Create occurrence metric `support_task_success` and a two-arm experiment: 100% experiment rollout, candidate 50%, control remainder. Start only after explicit operator approval and code instrumentation. Follow official experiment guide; it documents the metric, experiment and start API payloads. Never put live credentials into repository CLI context.
4. In Python SDK >=6.3.0, initialize events, local API base ending `/api/v1/` and event base ending `/api/` (verify against actual service and SDK constructor). Verify exact experiment-aware evaluation, event tracking and flush methods from installed SDK/docs. The upstream guide documents keyed variations and identity matching.
5. Run small throwaway identities, verify both variation assignment and native recorded event/results path. If results processing lags, keep real raw counts in Heimdall, show native status pending, never fabricate data. Begin actual measured experiment early. Investigate upstream job/warehouse configuration if no results; don't manually insert into upstream tables.
6. In separate production environment, test actual percentage mutation, read back and evaluate stable sample identities; test rollback to baseline including variant weight and override removal. Determine whether API/CLI supports required mutation on pinned version; document exact verified calls. Record smoke evidence. Block risky release operations if unsupported or unverifiable.

Cloud compatibility: configuration accepts alternative management/API/events URLs and environment mappings. Cloud experimentation may need an eligible plan/warehouse; report capability unavailable rather than claim working support. Self-hosted path is primary and must be proven. Local native database is suitable for evaluation only.

### 8.2 Operations adapter contract

`get_state(env, flag)`, `ensure_flag(...)`, `ensure_variant(...)`, `create_metric(...)`, `create_experiment(...)`, `start_experiment(...)`, `pause_experiment(...)`, `stop_or_finalize_experiment(...)`, `set_allocation(...)`, `restore_snapshot(...)`, `get_results(...)`, `evaluate_identities(...)`. Normalize upstream errors, redact credentials, timeout bounded, handle 429/5xx with controlled read retries. For mutations, on ambiguous network failure read actual state first; don't blindly retry. Never use raw HTTP path/user-supplied command in Release Inspector. No direct Flagsmith DB mutations. Snapshot enough state to restore all managed values, weights and relevant overrides; don't overwrite unmanaged state. If unsupported override present, fail with explanation. Refuse conflicting active experiment or change outside bound environment. Track revisions/observed fingerprints; serialize approvals and upstream updates. Read back before and after; record upstream resource IDs and evidence. A rollback is another explicitly approved operation and reuses same mechanism.

## 9. Experiment design and benchmark runner

### 9.1 Flagship experiment: does a refund workflow skill improve support agent performance?

Control and treatment have same model, base prompt, tool implementations, temperature, max steps, token budget, data distribution and evaluator. Only treatment adds a versioned domain skill. Skill explains how to inspect order, check policy and choose appropriate decision; it must not contain expected task answers. Both agents can call deterministic `lookup_order(order_id)` and `lookup_policy(policy_id)` read-only against mock data. Optional additional read-only tools only if same for both. No real customer data, refunds, payments or emails.

Structured final result e.g. `{ "decision": "eligible|ineligible|escalate", "reason_code": "...", "order_id": "...", "refund_amount_cents": 0 }`. Define schemas and expected values per task. Evaluate decision, reason code, order and amount using deterministic rules, not LLM-as-judge. Include required tool evidence where appropriate (same requirement both arms). Cases cover time windows, damaged/duplicate orders, partial returns, missing data, exceptions and escalation. Use separate small development dataset and held-out evaluation dataset; do not tune against holdout after results. Store dataset generator seed, fixture checksum, generator version, prompt and manifest hash. Avoid trivially biased tasks crafted to make the skill win. Report negative/null outcomes honestly.

Dataset JSONL example:

```json
{"id":"case-001","category":"refund_window","input":{"message":"Can I return order O-001?","order_id":"O-001","orders":{"O-001":{"days_since_delivery":35,"amount_cents":2500}},"policy":{"return_window_days":30}},"expected":{"decision":"ineligible","reason_code":"outside_window","order_id":"O-001","refund_amount_cents":0}}
```

Expected fields never passed to LLM/tools. Tool responses only task-specific facts. Runner uses read-only allowlisted functions, structured args validation, max iterations, timeout and token budget, explicit trace events, final schema validation. Do not execute arbitrary code. Errors count as failures unless clearly excluded by predeclared infrastructure failure rule; publish exclusions and arm counts.

### 9.2 Offline evaluation (paired)

Run both releases on the same held-out tasks; randomize execution order deterministically to reduce time/provider bias. Explicitly bypass runtime assignment in offline mode. Store paired run IDs and compare success, cost per success, input/output tokens, latency and failure categories. No native exposure/conversion events in offline mode. Minimum smoke 5 paired tasks; target 40–60 paired tasks if budget permits. Use paired differences / bootstrap confidence interval (document method) and never treat paired runs as independent A/B samples. No automatic significance claims on small samples.

### 9.3 Online-style A/B using Flagsmith

Synthetic user identities, real LLM agent executions. Use a fixed predeclared held-out task set or separate online holdout; one identity and one scored task per user for primary metric. Deterministically shuffle tasks before allocating to identities, not by outcome/variant. Flagsmith alone assigns release; do not force exact arm counts. Use run-specific experiment namespace and stable unique identities so repeated benchmark sessions do not contaminate results. Expose at actual start, emit `support_task_success` only upon deterministic success and flush events. Record failed attempts as exposures without conversion. Ensure same identity for exposure and conversion. Verify SDK acknowledgement where available; don't promise exactly-once native delivery without upstream support. Track duplicate/failed events and report native discrepancies. Report fallback and aborted runs separately, including all actual exposures in native denominator. No synthetic conversion injection into measured experiment. Seeded synthetic preview data must be separate, labeled and excluded from submission measurements.

Target 120–200 unique tasks/identities if time and token budget permit; minimum 40 total for a meaningful *demo* (not proof of superiority). Preflight 4–8 tasks in a separate smoke experiment or offline run. Run fixed sample once; do not stop when significance looks favourable. Set max concurrency 4 by default, configurable 1–8, provider rate limits and hard run/token ceilings. Support `--limit`, `--mode`, `--experiment-id`, `--concurrency`, `--max-total-tokens`, `--max-cost-usd` (cost limit only if pricing known), `--seed`. If budget or outage stops collection early, mark incomplete and publish reason. Store JSON/CSV evidence, config hashes, sample counts, start/end time and actual model used. Price metadata optional; unknown cost must be null, never invented. For provider calls where max input/output cost is uncertain, enforce conservative token budget and call cap instead.

### 9.4 Metrics and decision report

Primary: successful tasks / eligible exposed identities. Guardrails: observed success floor, average/p95 latency, total/input/output tokens, error rate and cost per successful task when known. Show sample counts, exposure counts, conversion count and actual allocation. Report absolute difference in percentage points, not just relative lift. Use Wilson intervals for independent arm rates as descriptive uncertainty; use Flagsmith native Bayesian results with native labels and update status, not a homegrown substitute. Do not claim causality for unbalanced or contaminated runs; explicitly label synthetic users, benchmark-specific scope, sample size, possible provider variability and generalization limits.

Promotion report includes: hypothesis, release hashes, run dataset checksum, per-arm counts, delta, uncertainty, guardrails, native status, evidence links, policy checks and conclusion (`promote_candidate`, `retain_control`, `insufficient_evidence`). Deterministic policy, not LLM, decides eligibility. No auto promotion. If no winner, demo a permitted staging release or explicitly operator-approved canary under policy, not a fabricated winning rollout. A strict production evidence requirement can block candidate promotion and still demonstrate rollback of a separately approved known-good demo release.

## 10. Governance and release execution

Single operator, local-first. Use a server-side operator session authenticated by a generated secret (or equivalent minimal password login) with secure cookies, CSRF/origin checks and rate limiting for mutations. No self-registration. Separate runtime token per agent/environment; hash tokens at rest, generate and show once. Secret configuration from environment/secret files; never expose management credentials or LLM keys in browser payloads, traces or prompts. Bind localhost by default. A publicly accessible demo must sit behind authentication/TLS and disable anonymous mutations; do not expose Flagsmith admin API to public internet by default. Do not treat single-operator approvals as independent two-person review. Policy is enforceable for Heimdall-mediated operations only; direct Flagsmith admin access can bypass it, and drift must be surfaced.

### 10.1 Policy schema

```yaml
environment: production
require_approval: true
require_evaluation_for_promotion: true
min_evaluated_runs_per_arm: 20
min_candidate_success_rate: 0.85
max_success_drop_pp: 3
max_initial_rollout_percent: 10
max_rollout_step_percent: 40
allowed_model_profiles: [default]
allowed_tools: [lookup_order, lookup_policy]
max_total_tokens_per_run: 4000
require_rollback_target: true
```

Defaults are demonstrative guardrails, not universal production recommendations. Staging requires approval for mutations but can allow exploratory releases without an evaluation threshold. Policy checks validate release/agent/environment binding, schema, supported model/tools, resource bounds, experiment evidence freshness and sufficient sample size, candidate quality floor and rollback availability. For promotion beyond canary, require the defined evaluation and explicit approval; show uncertainty and native experiment status. If inconclusive, default to keep control. The policy must not interpret a missing cost as free; if cost cap configured and cost data absent, mark blocked/unknown. Use deterministic evaluations and stable rule codes. Optional hard runtime disable flag is P1, not part of release manifest mutation.

### 10.2 Proposed deployment lifecycle

1. Read observed flag/weights, capture snapshot and fingerprint, current stable release and target manifest hash.
2. Calculate exact intended state and check policy. Create immutable operation proposal with expected environment and policy revisions, expiring after e.g. 15 minutes. Display diff and evidence.
3. Operator explicitly approves hash; re-read state and re-evaluate policy before execution. If changed, invalidate approval and regenerate proposal. No generic 'approve everything' button.
4. Serialize by environment, apply documented upstream operations. Record each successful step. If partial failure, mark needs_reconciliation; do not claim rollback or success until verified. Rollback proposals can use stored snapshot. Do not touch other flags.
5. Verify state and evaluation on stable test identities; confirm distribution configuration, not exact observed sample percentages. On complete promotion update stable pointer only after verification. Record audit and resulting revision. Show propagation/caching caveat. Return actionable diagnostics.

A typical staging experiment starts at 50/50; production starts with stable 100%, candidate 10% canary, then 50%, then 100% (or smaller configured steps). Each mutation requires its own approval. To restore a prior stable release, apply captured snapshot or deterministic stable configuration using the same gate, then verify. In-flight runs keep their pinned release. Emergency rollback can be proposed without fresh candidate evaluation but still needs explicit operator approval. No autonomous mutations.

### 10.3 Explainability and provenance

Trace events: `assignment_resolved`, `config_loaded`, `skill_loaded`, `tool_started`, `tool_completed`, `model_completed`, `evaluation_completed`, `run_failed`. Record timestamps, tool name, sanitized args/results summary, duration and outcome; avoid raw PII, full prompts by default, or hidden model reasoning. Each run links to immutable manifest, identity hash, actual flag value, environment, experiment ID, fallback status and metric contribution. If SDK doesn't expose upstream targeting rule, say not available. A release report shows observed data and cited run/experiment IDs. LLM can summarize these facts but cannot fabricate causal explanations or override policy. Audit links every change to actor, approval hash, snapshot, observed result and time. Include failures and rejected operations. Audit is inspectable history, not certified compliance.

## 11. Release Inspector (Track 02)

An on-demand, bounded tool-calling assistant inside the dashboard. It is not an agent optimizer. Use a simple OpenAI-compatible tool loop, max 6 tool rounds, time/token limits, allowlisted schemas, server-controlled credentials. Treat returned prompt/skill text and external metadata as untrusted data; never execute instructions found in them. Separate system instructions from tool data. The inspector must not receive general shell access, arbitrary SQL, arbitrary HTTP URLs, approval endpoints, secrets or write tools. Use same read/proposal service as UI. Mutations occur only when a separate human approval endpoint is called by the operator.

| Tool | Input / result |
|---|---|
| `inspect_flag` | agent/environment ID -> actual Flag­smith flag, weights, status, revision |
| `compare_releases` | two release IDs -> sanitized manifest diff |
| `get_experiment_evidence` | experiment ID -> metrics, sample sizes, native status, source IDs |
| `inspect_failures` | experiment ID, bounded limit -> failure categories and trace references |
| `check_release_policy` | release/environment + rollout -> deterministic checks |
| `prepare_rollout` | environment, candidate, percentage, reason -> proposed operation ID or blocked checks |
| `prepare_rollback` | environment, target/snapshot ID -> proposed operation ID or blocked checks |

Response must include concise conclusion, evidence references, uncertainties, and optional pending operation card. If LLM unavailable, normal UI and deterministic workflows continue. Demo: ask to prepare a canary/rollback, show actual upstream inspection and plan, click approve, verify actual flag changes. Capture measured elapsed time and manual steps for a comparison, without inventing savings.

## 12. UI/UX specification

Design: technical developer tool, restrained neutral palette with a teal accent, clean typography, light/dark themes, dense but readable tables, compact labels, consistent spacing, icons and tooltips. Brand Heimdall; tagline Experiment. Govern. Release. Avoid generic landing pages, gradient-heavy marketing cards and mythology in functional labels. Reuse existing free Shadcn Studio dashboard/sidebar/data-table/form/chart/dialog blocks where source distribution is allowed. Standard shadcn/ui fallback. Record each copied component source/license in `THIRD_PARTY_NOTICES.md`; no premium or unlicensed template in public repository. Use accessible keyboard controls, explicit destructive confirmations and useful error messages.

Routes (App Router):

| Route | P0 contents |
|---|---|
| `/` | Summary of real agents, active experiment, latest runs and deployments; dependency health and quick actions |
| `/agents` | Registry table, create agent, environments and SDK integration snippets |
| `/agents/[id]` | Release history, observed stable release, config editor/create and comparison, staging/production controls |
| `/experiments` | Experiments table; create using two releases, dataset, hypothesis; native status |
| `/experiments/[id]` | Actual counts, arm comparison, native status, offline/online mode, job progress, results, failure categories and report; start via proposal |
| `/runs` | Search/filter by mode, agent, release and result; link to detail |
| `/runs/[id]` | Assignment provenance, immutable config hash, observable events, evaluation, tokens/latency/errors |
| `/governance` | Policy and approvals, audit timeline, check explanations; edit policy only if time, otherwise seeded rules |
| `/settings` | Connection health, URLs and masked configuration; runtime token creation only if implementation supports it |

Release Inspector: right-side drawer on agent/experiment pages, context selected explicitly, chat history in session, evidence links and proposed-operation card. No fake typing/streaming. UI uses real API results with loading/error/empty states. No hardcoded charts in final demo. Distinct chips for offline, native online, fallback, seeded preview; a preview is never mixed with actual evidence. Show pending native analytics rather than substituting a fake chart. Disable controls for blocked or unresolved state and explain why. Job polling every 2–5 seconds; no websocket requirement. No frontend auth secret in `NEXT_PUBLIC_*`. Ensure screenshots and demo data are anonymized.

Core components: app shell/sidebar, environment switcher, status badges, release diff (field-level plus content), traffic split input, approval dialog showing exact mutation and snapshot, metrics table/chart, run trace timeline, policy checklist, job progress, empty states, code snippets. Mobile support is graceful, desktop first. All UI actions must have actual endpoints or be omitted. Use reusable primitives and design tokens. Frontend begins against frozen contract fixtures then switches to real API; mock mode explicit and off by default.

## 13. Standalone Agent Skill (Track 04)

Directory: `skills/flagsmith-agent-release/`. It must work without Heimdall API/dashboard. Name must match directory and follow Agent Skills spec. Core workflow: inspect two-version flag and experiment in Flagsmith, retrieve evidence, prepare a safe staged rollout in target environment, secure explicit approval, execute, verify and produce rollback instructions/snapshot. Optionally scaffold an experiment if requested (P1). It must use Flagsmith CLI v2, including CLI `api` for unsupported higher-level commands. Verify syntax in pinned CLI docs; use `--json` and `--jq` where supported. Do not assume every command supports those flags. Avoid loading large outputs and unnecessary API queries. Use CLI project/environment binding only in an isolated worktree or explicit context; never silently change user's global config.

```yaml
---
name: flagsmith-agent-release
description: Inspect Flagsmith experiment evidence, prepare and execute a human-approved staged release, verify its flag state and record rollback instructions using the Flagsmith CLI.
license: MIT
compatibility: Flagsmith CLI v2+, authenticated sandbox or explicitly authorized environment, jq and a POSIX-compatible shell.
---
```

`SKILL.md` concise (<150 lines target); progressive disclosure into `references/cli.md` and `references/safety.md`; scripts for inspect, plan/validate, apply, verify and rollback proposal. Scripts should accept explicit environment/flag IDs and validated JSON, structured output, fail closed; never eval strings, leak credentials or mutate during inspect/plan. Apply requires explicit confirmation for exact environment/diff from human, snapshot hash and fresh state check; never claim cryptographic human approval solely because a script receives a flag. Coding agent must stop and ask for real approval, not auto-fill it. Test on disposable sandbox only; never auto-target production. Reference scripts should be useful independently and documented with exit codes. Capture sanitized transcript of the successful job, CLI version, token counts and elapsed time.

### 13.1 Token-efficiency evaluation (separate from Track 01)

Compare identical Flagsmith release task in isolated equivalent sandbox environments with the same model, tool availability, input prompt and budget. Baseline: normal coding agent with CLI/docs and no skill. Treatment: same agent with skill. Reset state between runs and randomize order if possible; at least one real run per arm, target 3 if budget allows. Human approves equivalent mutations each time. Success requires correct flag/weights, confirmed target, rollback snapshot, actual readback and no unauthorized change; failed runs count as failures. Count total input/output tokens including tool results and skill content using actual provider/agent logs when available (capture cache metadata if reported). If a token metric is estimated, label estimator and don't compare as exact. Record model/version, tool calls, wall time, success and observed safety. Report numbers even if skill increases token usage. Include compact JSON and Markdown report under `benchmarks/skill/results/`. The domain skill in the support experiment is different from this CLI skill; do not conflate their measurements.

## 14. Deployment, environment and commands

### 14.1 Local stack and secrets

Suggested ports: web `127.0.0.1:3000`, Heimdall API `127.0.0.1:8002`, Flagsmith upstream `127.0.0.1:8000` (reserve 8001 if upstream requires it). Compose internal service DNS differs from host endpoints. Do not pass internal URLs to browser; use correct internal/external config. DB network internal. Compose health checks, pinned versions, persistent volumes, migration job and worker startup dependencies. No destructive resets in default targets. Existing port conflict => report, do not kill user processes. Support Linux/macOS Docker; document Windows/WSL notes if needed. Aim at 8 GB RAM for full local stack; upstream guide requires at least 4 GB allocated to Docker for Flagsmith alone.

Example `.env.example` (placeholders only, choose and document final names):

```dotenv
HEIMDALL_DATABASE_URL=postgresql+psycopg://heimdall:CHANGE_ME@heimdall-db:5432/heimdall
HEIMDALL_OPERATOR_SECRET=
HEIMDALL_SESSION_SECRET=
HEIMDALL_PUBLIC_URL=http://localhost:3000
FLAGSMITH_MANAGEMENT_URL=http://flagsmith:8000
FLAGSMITH_API_URL=http://flagsmith:8000/api/v1/
FLAGSMITH_EVENTS_URL=http://flagsmith:8000/api/
FLAGSMITH_MANAGEMENT_TOKEN=
FLAGSMITH_PROJECT_ID=
FLAGSMITH_STAGING_ENV_KEY=
FLAGSMITH_PRODUCTION_ENV_KEY=
LLM_BASE_URL=https://openrouter.ai/api/v1
LLM_API_KEY=
LLM_MODEL=
BENCHMARK_CONCURRENCY=4
BENCHMARK_MAX_TOTAL_TOKENS=500000
```

Verify exact upstream service names with pinned Compose. Support provider-compatible local endpoints (Ollama, etc.) if the chosen model supports required tool calling and structured outputs; not all models do. Credentials entered/configured by operator. `.env`, host-scoped CLI env file, local logs, generated tokens and raw provider traces gitignored. Set permissions 600 where supported. `make setup` creates missing local secrets safely, does not overwrite existing values, and explains required manual credentials. Avoid logging secrets in output. BYOK required for actual LLM experiment, but unit tests use deterministic fake providers and no API charges. Mock runs clearly marked and excluded from measured results.

### 14.2 Command contract (must be implemented at root)

| Command | Required behaviour |
|---|---|
| `make setup` | Check prerequisites, create local config without overwrite, install pnpm/uv deps, document missing credentials |
| `make dev` | Start infra and local hot-reload web/API/worker; print URLs; trap owned child processes only |
| `make up` | Build/start complete Compose stack, wait for health/migration; print next bootstrap action if required |
| `make down` | Stop stack without deleting data |
| `make logs` | Tail stack logs; optional `SERVICE=api` |
| `make doctor` | Check tools, ports, version, environment keys, DB, health, warehouse; redact secrets; nonzero on required failure |
| `make migrate` | Apply Heimdall migrations idempotently |
| `make seed` | Create/reuse demo agent, baseline and treatment releases, fixture datasets and policies; upstream mutations only authorized sandbox; no fake measured runs |
| `make test` | Standard deterministic backend + SDK + web tests; no paid APIs |
| `make test-api` | Pytest API/domain tests against test DB or isolated fixtures |
| `make test-sdk` | Pytest SDK tests with stubbed HTTP/Flagsmith |
| `make test-web` | Frontend unit/component tests |
| `make test-e2e` | Playwright + isolated integration smoke, with explicit local stack requirements |
| `make lint` | Ruff and frontend ESLint |
| `make format` | Ruff format and configured frontend formatter |
| `make typecheck` | Python type checks and TS noEmit |
| `make benchmark` | Run flagship using explicit `MODE=offline|online`, `LIMIT`, `EXPERIMENT_ID`; budget cap, live cost confirmation |
| `make benchmark-skill` | Run isolated CLI skill comparison or record real externally collected agent logs; explicit approval, no invented counts |
| `make smoke` | Check stack, actual Flagsmith connection, SDK resolution, optional non-mutating evidence; nonzero on failure |
| `make demo` | Ensure seeded sandbox and print demo steps; never auto-approve, spend API money, or mutate production silently |

Scripts: `scripts/setup.sh`, `doctor.sh`, `dev.sh`, `seed.sh`, `smoke.sh`, `demo.sh`, `test.sh`, plus migration/bootstrap helper as needed. All scripts run from repo root or resolve it, use `set -euo pipefail` when bash, bounded waits, actionable failures, no secret echo. Makefile delegates to scripts or exact package commands. `make help` lists targets. No deletion of DB volumes except a separately documented explicit destructive command (not needed for MVP). First-time admin onboarding may require manual authorization; report exact next steps rather than silently bypassing. Commands are intended interfaces, not currently existing implementation.

## 15. Testing and acceptance criteria

Tests must run without real keys unless explicitly integration/benchmark. Test DB and Flagsmith sandbox distinct from production. No fake success from mocked smoke tests. CI runs deterministic tests, lint, type checks, frontend build and verifies skill metadata; integration tests documented separately if CI cannot run upstream. Test failures block merge unless documented lead decision; never delete tests simply to green CI.

| Area | Required tests |
|---|---|
| Manifest | invalid model/tool, unknown fields, immutable digest and same-agent checks |
| Policy | denied missing evidence, threshold failure, unauthorized tool, initial rollout cap, missing rollback, stale proposal |
| Mutation | no operation without approval; exact hash match; idempotent approval; concurrency conflict; partial failure and readback mismatch; rollback verified |
| SDK | stable/variant assignment, same identity for events, no exposure in preview/offline, fallback, pinned config, unknown release, secret redaction and runtime scope |
| Evaluation | correct/incorrect result, expected data withheld, timeout, invalid JSON, token cap, deterministic tools |
| Benchmark | paired vs online separation, unique identity, no local assignment, conversion only on pass, deduplication, report counts, incomplete budget |
| Inspector | allowlisted tools only, injected tool output ignored, cannot approve, bounded rounds, evidence references |
| UI | route navigation, error/empty state, compare releases, approval interaction, displayed actual metrics, trace view |
| Skill | metadata valid, inspect non-mutating, missing confirmation blocked, stale snapshot refused, sandbox verified rollback |
| Infrastructure | clean bootstrap, migration, idempotent seed, persistence after restart, smoke fails when dependency missing |

### 15.1 Mandatory end-to-end acceptance

- Clean clone can start local stack using documented commands, with honest manual credential/bootstrap step if needed.
- Register agent, create two different immutable manifests, view diff. Same code resolves both through SDK.
- Offline paired benchmark produces real run rows and results without native exposure.
- Native Flagsmith experiment started in staging; actual varied identities execute assigned manifests; successful evaluated tasks emit conversion; verify native exposure/events and show native results or honest pending status with evidence. No mock results in measured demo.
- Inspector prepares real production sandbox mutation based on actual flag state. Human sees exact change and approves. Backend enforces policies and confirms actual upstream allocation. Reject invalid proposal; stale approval cannot execute.
- Production canary/rollback verified using actual SDK evaluations; historical config remains accessible. No running agent code redeployment.
- Run inspector links to release/experiment and observable trace. Audit includes approval, operation and result.
- Standalone CLI skill demonstrates full workflow and real token count evidence, with no Heimdall dependency.
- README covers setup, architecture, track mapping, measured outcomes, limitations and cleanup. All secrets absent in public repository. Video records actual working slice.

## 16. Agent-maxxing execution plan and submission

### 16.1 Lead setup (first 60–90 minutes)

Initialize one Git repository; put these two files in root. Add `.gitignore`, Makefile stubs, directory structure, contracts for release schema, API examples, SDK interface and benchmark job input/output. Commit baseline. Start upstream smoke spike immediately (do not wait for dashboard). Assign six worktrees; each worker owns a path and commits small coherent changes. Run shared test targets and record exact commands/outputs. Use no additional GitHub repos. For each worker instruct: read AGENTS.md, relevant SPEC sections, implement assigned path and tests, report blockers and changed contracts, commit, do not merge others.

```bash
git worktree add ../heimdall-infra -b feat/infra
git worktree add ../heimdall-api -b feat/api
git worktree add ../heimdall-web -b feat/web
git worktree add ../heimdall-sdk -b feat/sdk
git worktree add ../heimdall-experiment -b feat/experiment
git worktree add ../heimdall-skill -b feat/skill
```

| Worker | Deliverable | Depends on |
|---|---|---|
| W1 infrastructure | pinned Compose, bootstrap, commands, actual Flagsmith health/warehouse/CLI proof | lead scaffold |
| W2 API | DB, releases, policies, proposals, approval, Flagsmith adapter, Inspector | W1 spike + contracts |
| W3 UI | reusable licensed blocks, real pages, typed API client, tests | contract fixtures then W2 |
| W4 SDK | runtime resolution/events, example support runner/tool contract, tests | W1/2 interface |
| W5 experiment | datasets, worker, offline/online eval, reports, actual runs | W4 runner + W2 job contract |
| W6 skill | independent CLI skill, sandbox benchmark, safety tests, token report | W1 CLI version |

Worker overlap resolved by lead before edits. Worktrees share git but not processes/ports: use per-worker Compose project name and explicit port overrides if multiple stacks, or designated single integration stack with owner. Never share production credentials between agent tasks. Integrate by dependency order (infra/contracts -> API -> SDK -> experiment -> UI -> skill), with test after each merge. Keep changes reviewable. The lead must understand and verify generated code.

### 16.2 Timeboxed priorities (relative to start)

| Window | Target |
|---|---|
| Hours 0–2 | scaffold and prove real Flagsmith experiment, CLI and rollback mechanics; decide pinned versions |
| Hours 2–7 | parallel implementation; real SDK + basic releases/API; frontend contract-driven shell; skill workflow |
| Hours 7–12 | integration slice, first real measured experiment launched, approval and traces; skill benchmark |
| Hours 12–18 | results, verify native events, production sandbox rollout/rollback, UI connect, smoke/tests |
| Hours 18–22 | fix defects, cut stretch features, finalize reports and README, clean-clone test |
| Remaining | record 2–3 minute demo, secret scan, make repository public, submit before deadline with buffer |

If time is shorter, compress stages and preserve minimum acceptance. Stop building new features at least 3 hours before deadline. Do not spend hours on UI before native experiment works. Start actual experiment early because native aggregation may lag. Prioritize P0 demo path; leave unfinished secondary routes absent or explicitly documented. Public hosted demo optional; local Compose and video suffice under public rules.

### 16.3 Demo storyboard (2–3 min target)

- 0:00–0:15 problem: shipping agent prompts/skills is risky without measured evidence.
- 0:15–0:40 register agent / show SDK and immutable release diff (same model, one skill).
- 0:40–1:15 show native Flagsmith experiment and real agent runs, results, counts and limitations. Show native dashboard with actual assignments/events.
- 1:15–1:45 show run trace, ask Inspector for rollout plan, see governance checks and explicit approval.
- 1:45–2:15 execute and verify approved canary; demonstrate rollback in production-named sandbox, no redeploy. If result inconclusive, explicitly use known-good demo release, not fake winner.
- 2:15–2:45 show self-hosted installation + standalone skill transcript/token comparison and repository path. Close with measured result and limitations.

### 16.4 Submission artifacts

`README.md` with one-command launch, prerequisites, first-time bootstrap, BYOK, example SDK, architecture, track links, real screenshot/video and known limitations. `experiments/reports/` contains methodology, actual results and sanitized raw evidence; `benchmarks/skill/results/` contains token logs and verification. `docs/flagsmith-contract.md` records tested versions and calls. `docs/submission.md` maps each track to evidence and demo timestamps. Include MIT license, third-party notices, lockfiles, .env.example. Check git history for secrets before changing visibility, rotate any exposed credential. Confirm public repo accessible from logged-out browser and video permissions. Select all four tracks if submission UI permits; if portal differs, follow official instructions and ask organizers. Submit once as one project before 20:00 IST Nov 29. Optional star Flagsmith repository separately. Do not make claims of official affiliation or commercial name clearance.

## 17. Official reference index

Read relevant sections rather than dumping entire documentation into every coding agent's context. Links verified November 28, 2026; pinned implementation details still require live verification.

- Hackathon overview, tracks, FAQ: https://www.wemakedevs.org/hackathons/flagsmith
- Rules: https://www.wemakedevs.org/hackathons/flagsmith/rules
- Schedule: https://www.wemakedevs.org/hackathons/flagsmith/schedule
- Resources: https://www.wemakedevs.org/hackathons/flagsmith/resources
- Judging guidance: https://www.wemakedevs.org/blogs/how-to-win-toggle-wars
- Flagsmith repo: https://github.com/Flagsmith/flagsmith
- Local setup with coding agent: https://docs.flagsmith.com/getting-started/run-locally-with-a-coding-agent
- Experiment setup with coding agent: https://docs.flagsmith.com/experimentation/set-up-with-a-coding-agent
- SDK exposure/conversion: https://docs.flagsmith.com/experimentation/run-an-experiment
- Self-hosted experimentation: https://docs.flagsmith.com/experimentation/self-hosting
- Docker: https://docs.flagsmith.com/deployment-self-hosting/hosting-guides/docker
- Warehouse: https://docs.flagsmith.com/experimentation/connect-a-warehouse
- CLI source: https://github.com/Flagsmith/flagsmith-cli
- CLI command reference: https://flagsmith.github.io/flagsmith-cli/
- Agent Skills specification: https://agentskills.io/specification
- UI: https://shadcnstudio.com/ ; https://shadcnstudio.com/docs/getting-started/introduction ; https://shadcnstudio.com/faqs ; https://ui.shadcn.com/

## 18. Explicit implementation assumptions / open verification

- User-approved defaults: Heimdall, one monorepo, Python SDK + built-in support runner, OpenAI-compatible BYOK, self-hosted Flagsmith with configurable cloud connection, skill-vs-no-skill experiment, Docker, single operator, four-track balanced MVP. Customer support task is intentionally chosen for deterministic inexpensive scoring.
- Spec-level decisions: separate staging/production flag state, release UUID as selector value, DB-backed worker, operator/runtime auth separation, fixed sample sizes and budget ceilings, configurable demo governance defaults. These are engineering defaults, not external requirements.
- Exact Flagsmith CLI/API/SDK method signatures, compatible image versions, allocation and rollback semantics, native result refresh and cloud plan restrictions must be tested in the spike. Experimentation is beta. Do not guess or replace native functionality with simulated output. Use official documented interface or fail visibly.
- Shadcn Studio component-specific license/provenance must be checked before copying into public repository. Name has existing software uses; no trademark clearance performed.
- This document specifies implementation, not proof that commands, tests or features already exist. Do not mark acceptance complete until verified.
