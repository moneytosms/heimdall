# Heimdall API contract

Base `/api/v1`; root health endpoints `/health/live` and `/health/ready`. See SPEC §7 for the complete method/path inventory and §6.2 for states. All routes there are intended contracts, not implemented endpoints. No hidden side effects in GET. Operator auth controls management; scoped runtime auth controls only assigned agent/environment. Server derives actor, never trust actor from request. Limit request sizes and pagination; UTC ISO-8601 timestamps and UUID identifiers.

Errors: `fixtures/error.json`; 403 policy/auth, 409 conflict, 422 validation, 502/503 upstream failures. Use idempotency keys for mutations and run ingestion. No PATCH/DELETE for published releases.

POST `/agents/{id}/releases`: manifest from release schema; response is immutable server-generated release UUID, manifest and canonical digest. GET `/releases/{id}` returns same immutable payload. GET `/releases/{id}/diff?against=...` returns redacted structured differences. Exact envelope remains a lead-owned integration decision; do not invent incompatible clients.

POST `/environments/{id}/operations`: `fixtures/operation-proposal.json`; response `fixtures/operation-response.json`. POST `/operations/{id}/approve`: `fixtures/approval.json`, explicit human only; recheck exact hash, policy revision, observed state and snapshot, serialize per environment, then execute/read back. 409 on drift. Approve is never available to Inspector. POST `/operations/{id}/reject` rejects. GET `/operations/{id}` exposes checks and observed evidence. Rollback is a separate proposal.

POST `/runtime/resolve`: scoped descriptor and/or validation of SDK-observed release; example response `fixtures/runtime-descriptor.json`. It must never randomly assign. GET `/runtime/releases/{id}` retrieves immutable manifest with digest after scope check. POST `/runtime/runs` ingests idempotent sanitized telemetry. SDK and backend must agree exact request and release envelopes before implementing; descriptor experiment metadata is null until its structure is agreed.

POST `/experiments/{id}/jobs`: `fixtures/job-request.json`; `fixtures/job-response.json` illustrates queued progress. Online needs a running native experiment. Details in `benchmark.md`. Inspector may query allowlisted reads and propose only; no approval, arbitrary HTTP, shell or SQL.
