#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../../.." && pwd)"
SKILL="$ROOT/skills/flagsmith-agent-release"
SCRIPT="$SKILL/scripts/release.sh"
TEMP="$(mktemp -d "${TMPDIR:-/tmp}/flagsmith-skill-test.XXXXXX")"
trap 'rm -rf "$TEMP"' EXIT HUP INT TERM
mkdir -p "$TEMP/bin"
touch "$TEMP/isolated-flagsmith.json"

cat >"$TEMP/state.json" <<'EOF'
{"candidate_weight":0,"segments":0,"identities":0}
EOF
touch "$TEMP/mutations.log"

cat >"$TEMP/bin/flagsmith" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
if [[ "${1:-}" == "--version" ]]; then
  printf '%s\n' 'flagsmith version v2.0.0'
  exit 0
fi
while (($#)); do
  case "$1" in
    --api-url|--config-path|--project) shift 2 ;;
    --json|--no-input|--yes) shift ;;
    --jq) FAKE_JQ="${2:-}"; shift 2 ;;
    *) break ;;
  esac
done
COMMAND="${1:-}"; shift || true
case "$COMMAND" in
  environment)
    [[ "${1:-}" == get && "${2:-}" == "Staging" ]] || exit 20
    printf '{"id":2,"name":"Staging","project":123,"api_key":"%s"}\n' "$FLAGSMITH_ENVIRONMENT"
    ;;
  feature)
    [[ "${1:-}" == get && "${2:-}" == "support-agent-release" ]] || exit 21
    cat <<'JSON'
{"id":91,"name":"support-agent-release","description":"","type":"multivariate","default_value":"00000000-0000-4000-8000-000000000001","enabled":true,"variants":[{"id":31,"value":"00000000-0000-4000-8000-000000000002","weight":50,"key":"candidate"}]}
JSON
    ;;
  flag)
    if [[ "${1:-}" == get && "${2:-}" == "support-agent-release" ]]; then
      jq -c --argjson weight "$(jq -r '.candidate_weight' "$FAKE_STATE_FILE")" \
        --argjson segments "$(jq -r '.segments' "$FAKE_STATE_FILE")" \
        --argjson identities "$(jq -r '.identities' "$FAKE_STATE_FILE")" \
        '.variants[0].weight=$weight | .segment_overrides=$segments | .identity_overrides=$identities' <<'JSON'
{"feature":"support-agent-release","type":"multivariate","description":"","enabled":true,"value":"00000000-0000-4000-8000-000000000001","segment_overrides":0,"identity_overrides":0,"code_references":0,"lifecycle_stage":"","variants":[{"id":31,"key":"candidate","value":"00000000-0000-4000-8000-000000000002","weight":0}]}
JSON
    elif [[ "${1:-}" == update && "${2:-}" == "support-agent-release" ]]; then
      shift 2
      [[ "${1:-}" == --weight ]] || exit 22
      weight="${2#*=}"
      jq --argjson weight "$weight" '.candidate_weight=$weight' "$FAKE_STATE_FILE" >"$FAKE_STATE_FILE.new"
      mv "$FAKE_STATE_FILE.new" "$FAKE_STATE_FILE"
      printf '%s\n' "$weight" >>"$FAKE_MUTATIONS_FILE"
      printf '%s\n' '{"updated":true}'
    else
      exit 23
    fi
    ;;
  api)
    path="${1:-}"
    case "$path" in
      "api/v1/environments/${FLAGSMITH_ENVIRONMENT}/experiments/")
        printf '{"id":7,"name":"release-test","status":"%s","feature":{"id":91,"name":"support-agent-release","type":"MULTIVARIATE","initial_value":"00000000-0000-4000-8000-000000000001"},"started_at":"2026-11-28T00:00:00Z","ended_at":"2026-11-28T00:01:00Z","rollout_decision":null,"rollout_variant":null}\n' "${FAKE_EXPERIMENT_STATUS:-completed}"
        ;;
      "api/v1/environments/${FLAGSMITH_ENVIRONMENT}/experiments/7/results/")
        printf '{"as_of":"2026-11-28T00:01:00Z","last_error_at":null,"refresh_requested_at":null,"is_final":%s,"payload":{"variants":[]}}\n' "${FAKE_RESULTS_FINAL:-true}"
        ;;
      *) exit 24 ;;
    esac
    ;;
  evaluate)
    [[ "${1:-}" == "support-agent-release" && "${2:-}" == --identity ]] || exit 25
    weight="$(jq -r '.candidate_weight' "$FAKE_STATE_FILE")"
    value="00000000-0000-4000-8000-000000000001"
    if (( weight > 0 )); then value="00000000-0000-4000-8000-000000000002"; fi
    printf '{"name":"support-agent-release","enabled":true,"value":"%s","reason":"SPLIT","variant":"candidate"}\n' "$value"
    ;;
  *) exit 26 ;;
esac
EOF
chmod +x "$TEMP/bin/flagsmith"

export PATH="$TEMP/bin:$PATH"
export FLAGSMITH_CONFIG_PATH="$TEMP/isolated-flagsmith.json"
export FLAGSMITH_API_URL="http://localhost:8000"
export FLAGSMITH_ENVIRONMENT="fake-test-environment-key"
export FAKE_STATE_FILE="$TEMP/state.json"
export FAKE_MUTATIONS_FILE="$TEMP/mutations.log"

python3 "$SKILL/tests/validate_skill.py" >/dev/null

if FLAGSMITH_API_URL="http://flagsmith.example" bash "$SCRIPT" inspect --project 123 --environment Staging --flag support-agent-release --experiment 7 --output "$TEMP/remote-http.json" >/dev/null 2>&1; then
  echo "plaintext HTTP to a non-loopback host unexpectedly passed" >&2
  exit 1
else
  [[ "$?" == 2 ]]
fi
[[ ! -e "$TEMP/remote-http.json" ]]

FLAGSMITH_API_URL="http://127.0.0.1:8000" bash "$SCRIPT" inspect --project 123 --environment Staging --flag support-agent-release --experiment 7 --output "$TEMP/loopback-ip.json" >/dev/null
FLAGSMITH_API_URL="https://flagsmith.example" bash "$SCRIPT" inspect --project 123 --environment Staging --flag support-agent-release --experiment 7 --output "$TEMP/https-remote.json" >/dev/null

SNAPSHOT="$TEMP/snapshot.json"
PLAN="$TEMP/plan.json"
ROLLBACK="$TEMP/rollback.json"
IDENTITY="release-check-00000000-0000-4000-8000-000000000099"

inspect_output="$(bash "$SCRIPT" inspect --project 123 --environment Staging --flag support-agent-release --experiment 7 --output "$SNAPSHOT")"
jq -e '.status == "inspected" and .experiment_status == "completed" and .results_final == true and .candidate_percent == 0' <<<"$inspect_output" >/dev/null
mode="$(stat -c '%a' "$SNAPSHOT" 2>/dev/null || stat -f '%Lp' "$SNAPSHOT")"
[[ "$mode" == "600" ]]
! rg -q "$FLAGSMITH_ENVIRONMENT" "$SNAPSHOT"
[[ ! -s "$FAKE_MUTATIONS_FILE" ]]

jq '.context.api_url = "http://flagsmith.example"' "$SNAPSHOT" >"$TEMP/nonloopback-snapshot.json"
if bash "$SCRIPT" plan --snapshot "$TEMP/nonloopback-snapshot.json" --candidate-key candidate --target-percent 10 --decision promote_candidate --reason "Should reject insecure URL" --identity "$IDENTITY" --output "$TEMP/insecure-plan.json" >/dev/null 2>&1; then
  echo "plaintext HTTP snapshot unexpectedly passed" >&2
  exit 1
else
  [[ "$?" == 2 ]]
fi

plan_output="$(bash "$SCRIPT" plan --snapshot "$SNAPSHOT" --candidate-key candidate --target-percent 10 --decision promote_candidate --reason "Reviewed native results" --identity "$IDENTITY" --output "$PLAN")"
proposal_hash="$(jq -r '.proposal_sha256' "$PLAN")"
jq -e '.status == "proposed" and .from_candidate_percent == 0 and .to_candidate_percent == 10 and .proposal_sha256 == $hash' --arg hash "$proposal_hash" <<<"$plan_output" >/dev/null

if bash "$SCRIPT" apply --proposal "$PLAN" --approval-hash "$(printf '0%.0s' {1..64})" >/dev/null 2>&1; then
  echo "wrong approval unexpectedly passed" >&2
  exit 1
else
  [[ "$?" == 5 ]]
fi
[[ ! -s "$FAKE_MUTATIONS_FILE" ]]

jq '.candidate_weight=5' "$FAKE_STATE_FILE" >"$FAKE_STATE_FILE.new"
mv "$FAKE_STATE_FILE.new" "$FAKE_STATE_FILE"
if bash "$SCRIPT" apply --proposal "$PLAN" --approval-hash "$proposal_hash" >/dev/null 2>&1; then
  echo "stale state unexpectedly passed" >&2
  exit 1
else
  [[ "$?" == 6 ]]
fi
[[ ! -s "$FAKE_MUTATIONS_FILE" ]]
jq '.candidate_weight=0' "$FAKE_STATE_FILE" >"$FAKE_STATE_FILE.new"
mv "$FAKE_STATE_FILE.new" "$FAKE_STATE_FILE"

apply_output="$(bash "$SCRIPT" apply --proposal "$PLAN" --approval-hash "$proposal_hash")"
jq -e '.status == "verified" and .candidate_percent == 10' <<<"$apply_output" >/dev/null
[[ "$(jq -r '.candidate_weight' "$FAKE_STATE_FILE")" == 10 ]]
[[ "$(wc -l <"$FAKE_MUTATIONS_FILE" | tr -d ' ')" == 1 ]]

rollback_output="$(bash "$SCRIPT" rollback-proposal --proposal "$PLAN" --reason "Canary review requests restore" --identity "release-check-00000000-0000-4000-8000-000000000098" --output "$ROLLBACK")"
rollback_hash="$(jq -r '.proposal_sha256' "$ROLLBACK")"
jq -e '.status == "proposed" and .operation == "rollback" and .to_candidate_percent == 0' <<<"$rollback_output" >/dev/null
rollback_applied="$(bash "$SCRIPT" apply --proposal "$ROLLBACK" --approval-hash "$rollback_hash")"
jq -e '.status == "verified" and .candidate_percent == 0' <<<"$rollback_applied" >/dev/null
[[ "$(jq -r '.candidate_weight' "$FAKE_STATE_FILE")" == 0 ]]
[[ "$(wc -l <"$FAKE_MUTATIONS_FILE" | tr -d ' ')" == 2 ]]

export FAKE_EXPERIMENT_STATUS="running"
ACTIVE_SNAPSHOT="$TEMP/active.json"
bash "$SCRIPT" inspect --project 123 --environment Staging --flag support-agent-release --experiment 7 --output "$ACTIVE_SNAPSHOT" >/dev/null
if bash "$SCRIPT" plan --snapshot "$ACTIVE_SNAPSHOT" --candidate-key candidate --target-percent 10 --decision promote_candidate --reason "Should stop" --identity "$IDENTITY" --output "$TEMP/active-plan.json" >/dev/null 2>&1; then
  echo "running experiment unexpectedly passed" >&2
  exit 1
else
  [[ "$?" == 4 ]]
fi
[[ "$(wc -l <"$FAKE_MUTATIONS_FILE" | tr -d ' ')" == 2 ]]

echo "release script checks: passed"
