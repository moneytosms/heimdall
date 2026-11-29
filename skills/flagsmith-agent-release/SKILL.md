---
name: flagsmith-agent-release
description: Inspect Flagsmith experiment evidence, prepare and execute a human-approved staged release, verify flag state, and record rollback instructions with the Flagsmith CLI.
license: MIT
compatibility: Flagsmith CLI v2.0.0, Bash, jq, an isolated CLI config, and an explicitly selected Flagsmith environment.
---

# Flagsmith agent release

Use this skill to inspect one completed experiment and stage its candidate release through Flagsmith CLI v2.0.0. It works without Heimdall.

## Safety sequence

1. Confirm `flagsmith --version` reports `v2.0.0`, and that Bash and `jq` are available. Set `FLAGSMITH_CONFIG_PATH`, `FLAGSMITH_API_URL`, and `FLAGSMITH_ENVIRONMENT` in the private shell context. Use an isolated CLI config and explicitly name the project and environment. Never run `flagsmith init` in the user's repository or change global CLI configuration.
2. Read [CLI details](references/cli.md) and [safety rules](references/safety.md). Inspect with `scripts/release.sh inspect`; review the saved snapshot and CLI summary. Inspect is read-only.
3. Continue only when the snapshot shows one baseline UUID and one keyed candidate UUID, no segment or identity overrides, a `completed` experiment bound to that flag, and final native results. If anything is missing, running, paused, stale, or ambiguous, stop and report the exact blocker. Interpret the native result payload with the operator; never choose a winner automatically.
4. Prepare a proposal with `scripts/release.sh plan` using the inspected snapshot, candidate key, staged percentage, explicit decision (`promote_candidate` or `operator_requested_canary`), and reason. First rollout is capped at 10%; later increases are capped at 40 percentage points per proposal. Review the exact diff and SHA-256 proposal hash.
5. Show the environment, project, flag, candidate UUID, old and new allocation, experiment status, native result reference, reason, and proposal hash. Ask the operator to approve that exact hash. Wait for their actual response; never generate or assume approval.
6. After approval, run `scripts/release.sh apply` with the approved hash and a fresh synthetic `release-check-<uuid>` identity. The script re-reads state, rejects drift, applies one CLI weight update, then verifies readback and identity evaluation. It never retries or rolls back automatically. If it reports partial or uncertain state, stop and inspect before proposing another operation.
7. For rollback, run `scripts/release.sh rollback-proposal` against the applied proposal. Review and obtain separate approval for its new hash, then use `apply` and verify. The original snapshot and prior candidate weight define the rollback target.

The scripts require the private CLI context variables above plus an explicit project ID and environment name. They do not read `.env*`, print the environment key, change CLI configuration, create experiments, refresh results, or call any non-Flagsmith service. They write snapshots and proposals with mode `0600`.

## Script commands

```bash
bash scripts/release.sh inspect \
  --project 123 --environment Staging --flag support-agent-release \
  --experiment 7 --output /tmp/release-snapshot.json

bash scripts/release.sh plan \
  --snapshot /tmp/release-snapshot.json --candidate-key candidate \
  --target-percent 10 --decision promote_candidate \
  --reason "Native result reviewed; proposing 10 percent canary" \
  --identity release-check-<uuid> --output /tmp/release-proposal.json

bash scripts/release.sh apply \
  --proposal /tmp/release-proposal.json --approval-hash <approved-sha256>

bash scripts/release.sh rollback-proposal \
  --proposal /tmp/release-proposal.json \
  --reason "Rollback requested after canary review" \
  --identity release-check-<new-uuid> --output /tmp/rollback-proposal.json
```

`verify --proposal PATH` performs read-only state and synthetic identity checks. Exit codes and JSON errors are documented in [safety rules](references/safety.md). The scripts print summaries and hashes, not raw snapshots or credentials.

## Scope

The skill handles one candidate variant whose value and control default are release UUIDs. It does not create or start experiments, alter metrics, refresh native results, change overrides, or issue arbitrary API calls. See [CLI command reference](references/cli.md) for verified commands and endpoints.
