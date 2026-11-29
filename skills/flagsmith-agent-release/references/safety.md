# Safety and exit codes

## Preconditions

- Every operation names a numeric project ID, environment name, feature, and experiment ID. The CLI environment key and API URL must be supplied through the private shell environment. The CLI config path must be explicit and exist. The environment lookup must resolve to the supplied project and exact environment name.
- Use HTTPS for non-loopback Flagsmith API URLs. Plain HTTP is allowed only for `localhost` or a valid IPv4 loopback address in `127.0.0.0/8`.
- CLI v2.0.0 flag writes require Flagsmith 2.263.0 or newer. If the server rejects the write, stop and report the CLI error privately; do not try raw API workarounds.
- The experiment must be `completed`, its `feature.id` must match the selected feature, and native results must have `is_final: true` with a non-null payload. The operator reviews those results; scripts do not make promotion decisions.
- The feature must have exactly one keyed candidate variant and a different baseline UUID in `default_value`. The environment flag must be enabled and match those UUIDs. Any segment or identity override blocks a rollout.
- Initial candidate allocation may rise from 0 to at most 10%. Later proposals may increase by at most 40 percentage points. A rollout proposal cannot decrease allocation. Rollback is a separate proposal back to the prior snapshot weight.

## Approval and state checks

Each proposal contains the environment, feature, experiment and result fingerprint, current and target candidate weights, release UUIDs, reason, and a SHA-256 digest. Before applying, the script:

1. Recomputes the proposal digest and matches the supplied approval hash.
2. Fetches a fresh snapshot and requires its state fingerprint to match the approved precondition.
3. Makes exactly one keyed `flag update` call.
4. Reads the flag, experiment, and results again and checks the new weight and release values.
5. Evaluates one supplied synthetic identity without persistence and confirms its value is control or candidate.

Read-after-write mismatch is an uncertain/partial operation. The script stops; it does not retry, approve, or roll back. A rollback proposal has a new digest and needs a second explicit operator approval.

## Exit codes

| Code | Meaning |
|---:|---|
| 0 | Read or approved operation completed and verified. |
| 2 | Invalid arguments, JSON, or local requirements. |
| 3 | Unsupported CLI version or Flagsmith read failed. |
| 4 | Invalid feature, experiment, result, rollout, or override state. |
| 5 | Approval hash mismatch. |
| 6 | Snapshot stale or scope changed. |
| 7 | Mutation/readback/evaluation failed or remains uncertain. Inspect actual state; do not retry automatically. |

Errors are one-line JSON on stderr. CLI stderr is suppressed so environment keys and instance details are not echoed. If more diagnosis is needed, the operator may run the exact read-only CLI command in their private terminal.
