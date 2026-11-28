#!/usr/bin/env bash
set -euo pipefail
set +x 2>/dev/null || true
umask 077

die() {
  local code="$1" kind="$2" message="$3"
  jq -cn --arg error "$kind" --arg message "$message" '{error:$error,message:$message}' >&2
  exit "$code"
}

usage() {
  cat >&2 <<'EOF'
Usage:
  release.sh inspect --project ID --environment NAME --flag NAME --experiment ID --output PATH
  release.sh plan --snapshot PATH --candidate-key KEY --target-percent INT --decision promote_candidate|operator_requested_canary --reason TEXT --identity release-check-UUID --output PATH
  release.sh apply --proposal PATH --approval-hash SHA256
  release.sh verify --proposal PATH
  release.sh rollback-proposal --proposal PATH --reason TEXT --identity release-check-UUID --output PATH
EOF
  exit 2
}

sha256_stream() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum | awk '{print $1}'
  elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 | awk '{print $1}'
  else
    die 2 "missing_hash_tool" "Install sha256sum or shasum."
  fi
}

sha256_file() {
  if command -v sha256sum >/dev/null 2>&1; then
    sha256sum "$1" | awk '{print $1}'
  elif command -v shasum >/dev/null 2>&1; then
    shasum -a 256 "$1" | awk '{print $1}'
  else
    die 2 "missing_hash_tool" "Install sha256sum or shasum."
  fi
}

require_tools() {
  if ! command -v jq >/dev/null 2>&1; then
    printf '%s\n' '{"error":"missing_jq","message":"Install jq."}' >&2
    exit 2
  fi
  if ! command -v sha256sum >/dev/null 2>&1 && ! command -v shasum >/dev/null 2>&1; then
    die 2 "missing_hash_tool" "Install sha256sum or shasum."
  fi
}

validate_api_url() {
  local url="$1" host octet
  if [[ "$url" =~ ^https://[A-Za-z0-9.-]+(:[0-9]{1,5})?/?$ ]]; then
    return 0
  fi
  [[ "$url" =~ ^http://([A-Za-z0-9.-]+)(:[0-9]{1,5})?/?$ ]] || die 2 "invalid_api_url" "FLAGSMITH_API_URL must be a plain http(s) origin without user-info, path, query, or fragment."
  host="${BASH_REMATCH[1],,}"
  [[ "$host" == "localhost" ]] && return 0
  if [[ "$host" =~ ^127\.([0-9]{1,3}\.){2}[0-9]{1,3}$ ]]; then
    local -a octets
    IFS=. read -r -a octets <<<"$host"
    for octet in "${octets[@]:1}"; do
      ((10#$octet <= 255)) || die 2 "invalid_api_url" "Use HTTPS except for a valid loopback Flagsmith URL."
    done
    return 0
  fi
  die 2 "insecure_api_url" "Use HTTPS except for loopback Flagsmith URLs."
}

require_context() {
  require_tools
  [[ -n "${FLAGSMITH_CONFIG_PATH:-}" && -f "$FLAGSMITH_CONFIG_PATH" ]] || die 2 "missing_context" "Set FLAGSMITH_CONFIG_PATH to an existing isolated flagsmith.json."
  [[ -n "${FLAGSMITH_API_URL:-}" ]] || die 2 "missing_context" "Set FLAGSMITH_API_URL explicitly."
  [[ -n "${FLAGSMITH_ENVIRONMENT:-}" ]] || die 2 "missing_context" "Set FLAGSMITH_ENVIRONMENT in the private CLI context."
  validate_api_url "$FLAGSMITH_API_URL"
  local version
  version="$(flagsmith --version 2>/dev/null)" || die 3 "cli_unavailable" "Flagsmith CLI is unavailable."
  [[ "$version" == "flagsmith version v2.0.0" ]] || die 3 "unsupported_cli" "This skill is pinned to Flagsmith CLI v2.0.0."
}

cli() {
  flagsmith --api-url "$FLAGSMITH_API_URL" --config-path "$FLAGSMITH_CONFIG_PATH" \
    --project "$CURRENT_PROJECT" --json --no-input "$@"
}

validate_scope() {
  local project="$1" environment="$2" flag="$3" experiment="$4"
  [[ "$project" =~ ^[1-9][0-9]*$ ]] || die 2 "invalid_project" "Project must be a positive numeric ID."
  [[ "$experiment" =~ ^[1-9][0-9]*$ ]] || die 2 "invalid_experiment" "Experiment must be a positive numeric ID."
  [[ "$flag" =~ ^[A-Za-z0-9_.-]+$ ]] || die 2 "invalid_flag" "Flag name contains unsupported characters."
  [[ -n "$environment" && "$environment" != *$'\n'* ]] || die 2 "invalid_environment" "Environment name is required."
}

new_temp_dir() {
  TMP_DIR="$(mktemp -d "${TMPDIR:-/tmp}/flagsmith-release.XXXXXX")" || die 2 "temp_failed" "Could not create a private temporary directory."
  chmod 700 "$TMP_DIR"
  trap 'rm -rf "$TMP_DIR"' EXIT HUP INT TERM
}

write_new_file() {
  local output="$1" source="$2" temp
  [[ ! -e "$output" ]] || die 2 "output_exists" "Refusing to overwrite an existing output file."
  mkdir -p "$(dirname "$output")"
  temp="$(mktemp "${output}.XXXXXX")" || die 2 "write_failed" "Could not create output file."
  chmod 600 "$temp"
  cp "$source" "$temp"
  mv "$temp" "$output"
}

fingerprint_snapshot() {
  jq -S -c '{context:{api_url:.context.api_url,project_id:.context.project_id,environment:.context.environment,flag:.context.flag,experiment_id:.context.experiment_id},feature,flag_state,experiment,results}' "$1" | sha256_stream
}

collect_snapshot() {
  local project="$1" environment="$2" flag="$3" experiment="$4" output="$5" label="$6"
  local env_raw env_key env_meta feature_json flag_json experiment_json results_json filter now hash temp
  CURRENT_PROJECT="$project"
  validate_scope "$project" "$environment" "$flag" "$experiment"

  env_raw="$(cli environment get "$environment" 2>/dev/null)" || die 3 "flagsmith_read_failed" "Could not resolve the named Flagsmith environment."
  jq -e --arg name "$environment" --argjson project "$project" '.name == $name and .project == $project and (.api_key | type == "string" and length > 0)' <<<"$env_raw" >/dev/null || die 6 "environment_mismatch" "Environment name or project did not match the explicit scope."
  env_key="$(jq -er '.api_key' <<<"$env_raw")" || die 6 "environment_mismatch" "Environment key was not returned by the selected environment."
  [[ "$env_key" == "$FLAGSMITH_ENVIRONMENT" ]] || die 6 "environment_mismatch" "FLAGSMITH_ENVIRONMENT does not match the explicitly named environment."
  env_meta="$(jq -c '{id,name,project}' <<<"$env_raw")"
  unset env_raw env_key

  feature_json="$(cli feature get "$flag" 2>/dev/null)" || die 3 "flagsmith_read_failed" "Could not read the selected feature."
  flag_json="$(cli flag get "$flag" 2>/dev/null)" || die 3 "flagsmith_read_failed" "Could not read the selected environment flag."
  filter=".results[] | select(.id == ${experiment}) | {id:.id,name:.name,status:.status,feature:{id:.feature.id,name:.feature.name,type:.feature.type,initial_value:.feature.initial_value},started_at:.started_at,ended_at:.ended_at,rollout_decision:.rollout_decision,rollout_variant:.rollout_variant}"
  experiment_json="$(cli api "api/v1/environments/${FLAGSMITH_ENVIRONMENT}/experiments/" --jq "$filter" 2>/dev/null)" || die 3 "flagsmith_read_failed" "Could not read the selected experiment."
  [[ -n "$experiment_json" ]] || die 4 "experiment_missing" "The selected experiment was not returned for this environment."
  results_json="$(cli api "api/v1/environments/${FLAGSMITH_ENVIRONMENT}/experiments/${experiment}/results/" --jq '{as_of:.as_of,last_error_at:.last_error_at,refresh_requested_at:.refresh_requested_at,is_final:.is_final,payload:.payload}' 2>/dev/null)" || die 3 "flagsmith_read_failed" "Could not read native experiment results."
  jq -e . <<<"$feature_json" >/dev/null || die 3 "invalid_flagsmith_json" "Feature output was not JSON."
  jq -e . <<<"$flag_json" >/dev/null || die 3 "invalid_flagsmith_json" "Flag output was not JSON."
  jq -e . <<<"$experiment_json" >/dev/null || die 3 "invalid_flagsmith_json" "Experiment output was not JSON."
  jq -e . <<<"$results_json" >/dev/null || die 3 "invalid_flagsmith_json" "Result output was not JSON."

  now="$(date -u +'%Y-%m-%dT%H:%M:%SZ')"
  temp="$TMP_DIR/${label}-snapshot.json"
  jq -n \
    --arg captured_at "$now" --arg api_url "$FLAGSMITH_API_URL" \
    --argjson project_id "$project" --argjson environment "$env_meta" \
    --arg flag "$flag" --argjson experiment_id "$experiment" \
    --arg cli_version "v2.0.0" --argjson feature "$feature_json" \
    --argjson flag_state "$flag_json" --argjson experiment "$experiment_json" \
    --argjson results "$results_json" \
    '{schema_version:1,captured_at:$captured_at,cli_version:$cli_version,context:{api_url:$api_url,project_id:$project_id,environment:{id:$environment.id,name:$environment.name,project:$environment.project},flag:$flag,experiment_id:$experiment_id},feature:$feature,flag_state:$flag_state,experiment:$experiment,results:$results}' >"$temp" || die 3 "snapshot_failed" "Could not assemble the Flagsmith snapshot."
  hash="$(fingerprint_snapshot "$temp")"
  jq --arg hash "$hash" '. + {state_sha256:$hash}' "$temp" >"$output" || die 3 "snapshot_failed" "Could not fingerprint the Flagsmith snapshot."
  chmod 600 "$output"
}

snapshot_summary() {
  jq -c --arg path "$1" '{status:"inspected",snapshot_path:$path,state_sha256:.state_sha256,project_id:.context.project_id,environment:.context.environment.name,flag:.context.flag,experiment_id:.context.experiment_id,experiment_status:.experiment.status,results_final:.results.is_final,candidate_key:(.flag_state.variants[0].key // null),candidate_value:(.flag_state.variants[0].value // null),candidate_percent:(.flag_state.variants[0].weight // null),control_value:.flag_state.value}' "$1"
}

check_release_state() {
  local snapshot="$1" candidate_key="$2" api_url
  api_url="$(jq -er '.context.api_url | strings' "$snapshot")" || die 4 "unsafe_state" "Snapshot API URL is missing or invalid."
  validate_api_url "$api_url"
  jq -e --arg key "$candidate_key" '
    .schema_version == 1 and .cli_version == "v2.0.0" and
    (.context.project_id | type == "number" and . > 0) and
    (.context.environment.id | type == "number" and . > 0) and
    .context.environment.project == .context.project_id and
    (.context.environment.name | type == "string" and length > 0) and
    (.context.api_url | type == "string" and test("^https?://[A-Za-z0-9.-]+(:[0-9]{1,5})?/?$")) and
    (.context.flag | type == "string" and test("^[A-Za-z0-9_.-]+$")) and
    (.context.experiment_id | type == "number" and . > 0) and
    .feature.type == "multivariate" and .flag_state.type == "multivariate" and
    .feature.name == .context.flag and .flag_state.feature == .context.flag and
    (.feature.variants | length) == 1 and (.flag_state.variants | length) == 1 and
    ($key | test("^[A-Za-z0-9_-]+$")) and $key != "control" and
    .feature.variants[0].key == $key and .flag_state.variants[0].key == $key and
    .feature.variants[0].id == .flag_state.variants[0].id and
    (.feature.default_value | type == "string" and test("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")) and
    (.feature.variants[0].value | type == "string" and test("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")) and
    .feature.default_value != .feature.variants[0].value and
    .flag_state.value == .feature.default_value and .flag_state.enabled == true and
    .flag_state.variants[0].value == .feature.variants[0].value and
    (.flag_state.variants[0].weight | type == "number" and . >= 0 and . <= 100) and
    .flag_state.segment_overrides == 0 and .flag_state.identity_overrides == 0 and
    .experiment.status == "completed" and .experiment.feature.id == .feature.id and
    .experiment.feature.name == .feature.name and .experiment.feature.initial_value == .feature.default_value and
    .results.is_final == true and .results.payload != null
  ' "$snapshot" >/dev/null || die 4 "unsafe_state" "Feature, experiment, result, UUID, or override preconditions failed."
}

verify_snapshot() {
  local snapshot="$1" proposal="$2" eval_json target key baseline candidate identity flag
  target="$(jq -er '.to_candidate_percent' "$proposal")"
  key="$(jq -er '.release.candidate_key' "$proposal")"
  baseline="$(jq -er '.release.control_uuid' "$proposal")"
  candidate="$(jq -er '.release.candidate_uuid' "$proposal")"
  identity="$(jq -er '.verification_identity' "$proposal")"
  flag="$(jq -er '.context.flag' "$proposal")"
  check_release_state "$snapshot" "$key"
  jq -e --arg key "$key" --arg baseline "$baseline" --arg candidate "$candidate" --argjson target "$target" '
    .feature.default_value == $baseline and .feature.variants[0].value == $candidate and
    .flag_state.variants[0].weight == $target and .flag_state.variants[0].value == $candidate and
    .flag_state.value == $baseline
  ' "$snapshot" >/dev/null || die 7 "readback_mismatch" "Fresh flag readback did not match the approved allocation and release UUIDs."

  eval_json="$(cli evaluate "$flag" --identity "$identity" 2>/dev/null)" || die 7 "evaluation_failed" "Synthetic identity evaluation failed after readback."
  jq -e --arg flag "$flag" --arg baseline "$baseline" --arg candidate "$candidate" \
    '.name == $flag and .enabled == true and (.value == $baseline or .value == $candidate)' \
    <<<"$eval_json" >/dev/null || die 7 "evaluation_mismatch" "Synthetic identity did not resolve to an approved release UUID."
  jq -cn --arg state "verified" --arg hash "$(jq -r '.state_sha256' "$snapshot")" \
    --arg identity_hash "$(printf '%s' "$identity" | sha256_stream)" \
    --argjson target "$target" --arg key "$key" --arg flag "$flag" \
    '{status:$state,flag:$flag,candidate_key:$key,candidate_percent:$target,state_sha256:$hash,verification_identity_sha256:$identity_hash}'
}

proposal_hash() {
  jq -S -c 'del(.proposal_sha256)' "$1" | sha256_stream
}

validate_proposal() {
  local path="$1" stored computed
  jq -e '.schema_version == 1 and (.operation == "rollout" or .operation == "rollback") and (.proposal_sha256 | type == "string")' "$path" >/dev/null || die 2 "invalid_proposal" "Proposal JSON is invalid."
  stored="$(jq -r '.proposal_sha256' "$path")"
  computed="$(proposal_hash "$path")"
  [[ "$stored" == "$computed" ]] || die 2 "proposal_hash_invalid" "Proposal contents do not match their recorded SHA-256."
}

make_proposal() {
  local snapshot="$1" operation="$2" target="$3" decision="$4" reason="$5" identity="$6" original_hash="$7" output="$8"
  local current candidate_key control_uuid candidate_uuid project environment flag experiment context result_hash source_state source_file now temp hash
  [[ "$identity" =~ ^release-check-[A-Za-z0-9-]{8,}$ ]] || die 2 "invalid_identity" "Use a synthetic release-check-<uuid> identity."
  [[ -n "$reason" && ${#reason} -le 500 ]] || die 2 "invalid_reason" "Reason must contain 1 to 500 characters."
  [[ ! -e "$output" ]] || die 2 "output_exists" "Refusing to overwrite an existing proposal."
  [[ "$(fingerprint_snapshot "$snapshot")" == "$(jq -r '.state_sha256' "$snapshot")" ]] || die 2 "snapshot_hash_invalid" "Snapshot contents do not match their recorded state fingerprint."
  candidate_key="$(jq -er '.feature.variants[0].key' "$snapshot")"
  check_release_state "$snapshot" "$candidate_key"
  current="$(jq -er '.flag_state.variants[0].weight' "$snapshot")"
  [[ "$current" =~ ^[0-9]+([.]0+)?$ ]] || die 4 "unsafe_weight" "Current candidate allocation is not an integer percentage."
  current="${current%%.*}"
  [[ "$target" =~ ^(0|[1-9][0-9]*)$ && "$target" -le 100 ]] || die 2 "invalid_weight" "Target must be an integer from 0 to 100."
  if [[ "$operation" == "rollout" ]]; then
    (( target > current )) || die 4 "unsafe_rollout" "A rollout must increase candidate allocation."
    if (( current == 0 )); then (( target <= 10 )) || die 4 "unsafe_rollout" "Initial candidate allocation is capped at 10 percent."; else (( target - current <= 40 )) || die 4 "unsafe_rollout" "Each later increase is capped at 40 percentage points."; fi
  else
    (( target < current )) || die 4 "unsafe_rollback" "Rollback target must be below the currently verified allocation."
  fi
  [[ "$decision" == "promote_candidate" || "$decision" == "operator_requested_canary" || "$decision" == "rollback" ]] || die 2 "invalid_decision" "Decision must be promote_candidate, operator_requested_canary, or rollback."
  control_uuid="$(jq -r '.feature.default_value' "$snapshot")"
  candidate_uuid="$(jq -r '.feature.variants[0].value' "$snapshot")"
  project="$(jq -r '.context.project_id' "$snapshot")"
  environment="$(jq -c '.context.environment' "$snapshot")"
  flag="$(jq -r '.context.flag' "$snapshot")"
  experiment="$(jq -r '.context.experiment_id' "$snapshot")"
  context="$(jq -c '.context | {api_url,project_id,environment,flag,experiment_id}' "$snapshot")"
  result_hash="$(jq -S -c '.results' "$snapshot" | sha256_stream)"
  source_state="$(jq -r '.state_sha256' "$snapshot")"
  source_file="$(sha256_file "$snapshot")"
  now="$(date -u +'%Y-%m-%dT%H:%M:%SZ')"
  temp="$TMP_DIR/proposal.json"
  jq -n \
    --arg operation "$operation" --arg created_at "$now" --argjson context "$context" \
    --arg source_state "$source_state" --arg source_file "$source_file" \
    --arg result_hash "$result_hash" --arg candidate_key "$candidate_key" \
    --arg control_uuid "$control_uuid" --arg candidate_uuid "$candidate_uuid" \
    --argjson from "$current" --argjson to "$target" --arg decision "$decision" \
    --arg reason "$reason" --arg identity "$identity" --arg original_hash "$original_hash" \
    '{schema_version:1,operation:$operation,created_at:$created_at,context:$context,source_state_sha256:$source_state,source_snapshot_sha256:$source_file,experiment:{id:$context.experiment_id,status:"completed",results_sha256:$result_hash},release:{candidate_key:$candidate_key,control_uuid:$control_uuid,candidate_uuid:$candidate_uuid},from_candidate_percent:$from,to_candidate_percent:$to,decision:$decision,reason:$reason,verification_identity:$identity,original_proposal_sha256:(if $original_hash == "" then null else $original_hash end)}' >"$temp"
  hash="$(proposal_hash "$temp")"
  jq --arg hash "$hash" '. + {proposal_sha256:$hash}' "$temp" >"$temp.final"
  write_new_file "$output" "$temp.final"
}

parse_args() {
  local cmd="$1"; shift
  PROJECT="" ENVIRONMENT="" FLAG="" EXPERIMENT="" OUTPUT="" SNAPSHOT="" PROPOSAL="" CANDIDATE_KEY="" TARGET="" DECISION="" REASON="" IDENTITY="" APPROVAL=""
  while (($#)); do
    case "$1" in
      --project) (($# >= 2)) || usage; PROJECT="${2:-}"; shift 2 ;;
      --environment) (($# >= 2)) || usage; ENVIRONMENT="${2:-}"; shift 2 ;;
      --flag) (($# >= 2)) || usage; FLAG="${2:-}"; shift 2 ;;
      --experiment) (($# >= 2)) || usage; EXPERIMENT="${2:-}"; shift 2 ;;
      --output) (($# >= 2)) || usage; OUTPUT="${2:-}"; shift 2 ;;
      --snapshot) (($# >= 2)) || usage; SNAPSHOT="${2:-}"; shift 2 ;;
      --proposal) (($# >= 2)) || usage; PROPOSAL="${2:-}"; shift 2 ;;
      --candidate-key) (($# >= 2)) || usage; CANDIDATE_KEY="${2:-}"; shift 2 ;;
      --target-percent) (($# >= 2)) || usage; TARGET="${2:-}"; shift 2 ;;
      --decision) (($# >= 2)) || usage; DECISION="${2:-}"; shift 2 ;;
      --reason) (($# >= 2)) || usage; REASON="${2:-}"; shift 2 ;;
      --identity) (($# >= 2)) || usage; IDENTITY="${2:-}"; shift 2 ;;
      --approval-hash) (($# >= 2)) || usage; APPROVAL="${2:-}"; shift 2 ;;
      *) usage ;;
    esac
  done
  case "$cmd" in
    inspect)
      [[ -n "$PROJECT" && -n "$ENVIRONMENT" && -n "$FLAG" && -n "$EXPERIMENT" && -n "$OUTPUT" ]] || usage
      [[ ! -e "$OUTPUT" ]] || die 2 "output_exists" "Refusing to overwrite an existing snapshot."
      require_context; validate_scope "$PROJECT" "$ENVIRONMENT" "$FLAG" "$EXPERIMENT"
      new_temp_dir; collect_snapshot "$PROJECT" "$ENVIRONMENT" "$FLAG" "$EXPERIMENT" "$TMP_DIR/inspect.json" "inspect"
      write_new_file "$OUTPUT" "$TMP_DIR/inspect.json"
      snapshot_summary "$OUTPUT" ;;
    plan)
      [[ -n "$SNAPSHOT" && -n "$CANDIDATE_KEY" && -n "$TARGET" && -n "$DECISION" && -n "$REASON" && -n "$IDENTITY" && -n "$OUTPUT" ]] || usage
      [[ -f "$SNAPSHOT" ]] || die 2 "snapshot_missing" "Snapshot file does not exist."
      require_tools; jq -e . "$SNAPSHOT" >/dev/null || die 2 "invalid_snapshot" "Snapshot is not valid JSON."
      new_temp_dir
      check_release_state "$SNAPSHOT" "$CANDIDATE_KEY"
      make_proposal "$SNAPSHOT" "rollout" "$TARGET" "$DECISION" "$REASON" "$IDENTITY" "" "$OUTPUT"
      jq -c '{status:"proposed",operation,context,from_candidate_percent,to_candidate_percent,decision,reason,proposal_sha256}' "$OUTPUT" ;;
    apply)
      [[ -n "$PROPOSAL" && -n "$APPROVAL" ]] || usage
      [[ -f "$PROPOSAL" ]] || die 2 "proposal_missing" "Proposal file does not exist."
      require_context; new_temp_dir; validate_proposal "$PROPOSAL"
      actual_hash="$(jq -r '.proposal_sha256' "$PROPOSAL")"
      [[ "$APPROVAL" =~ ^[0-9a-f]{64}$ && "$APPROVAL" == "$actual_hash" ]] || die 5 "approval_mismatch" "Approval hash must exactly match the reviewed proposal."
      PROJECT="$(jq -r '.context.project_id' "$PROPOSAL")"; ENVIRONMENT="$(jq -r '.context.environment.name' "$PROPOSAL")"
      FLAG="$(jq -r '.context.flag' "$PROPOSAL")"; EXPERIMENT="$(jq -r '.context.experiment_id' "$PROPOSAL")"
      validate_scope "$PROJECT" "$ENVIRONMENT" "$FLAG" "$EXPERIMENT"
      [[ "$FLAGSMITH_API_URL" == "$(jq -r '.context.api_url' "$PROPOSAL")" ]] || die 6 "scope_mismatch" "API URL changed after proposal review."
      collect_snapshot "$PROJECT" "$ENVIRONMENT" "$FLAG" "$EXPERIMENT" "$TMP_DIR/fresh.json" "fresh"
      fresh_hash="$(jq -r '.state_sha256' "$TMP_DIR/fresh.json")"
      [[ "$fresh_hash" == "$(jq -r '.source_state_sha256' "$PROPOSAL")" ]] || die 6 "stale_snapshot" "Flagsmith state changed after proposal review; prepare a new proposal."
      key="$(jq -r '.release.candidate_key' "$PROPOSAL")"; target="$(jq -r '.to_candidate_percent' "$PROPOSAL")"
      check_release_state "$TMP_DIR/fresh.json" "$key"
      if ! cli --yes flag update "$FLAG" --weight "${key}=${target}" >/dev/null 2>"$TMP_DIR/mutation.stderr"; then
        die 7 "mutation_uncertain" "CLI mutation returned an error; no retry or rollback was attempted. Inspect actual state before proceeding."
      fi
      collect_snapshot "$PROJECT" "$ENVIRONMENT" "$FLAG" "$EXPERIMENT" "$TMP_DIR/after.json" "after"
      verify_snapshot "$TMP_DIR/after.json" "$PROPOSAL"
      ;;
    verify)
      [[ -n "$PROPOSAL" ]] || usage
      [[ -f "$PROPOSAL" ]] || die 2 "proposal_missing" "Proposal file does not exist."
      require_context; new_temp_dir; validate_proposal "$PROPOSAL"
      PROJECT="$(jq -r '.context.project_id' "$PROPOSAL")"; ENVIRONMENT="$(jq -r '.context.environment.name' "$PROPOSAL")"
      FLAG="$(jq -r '.context.flag' "$PROPOSAL")"; EXPERIMENT="$(jq -r '.context.experiment_id' "$PROPOSAL")"
      [[ "$FLAGSMITH_API_URL" == "$(jq -r '.context.api_url' "$PROPOSAL")" ]] || die 6 "scope_mismatch" "API URL changed after proposal review."
      collect_snapshot "$PROJECT" "$ENVIRONMENT" "$FLAG" "$EXPERIMENT" "$TMP_DIR/verify.json" "verify"
      verify_snapshot "$TMP_DIR/verify.json" "$PROPOSAL" ;;
    rollback-proposal)
      [[ -n "$PROPOSAL" && -n "$REASON" && -n "$IDENTITY" && -n "$OUTPUT" ]] || usage
      [[ -f "$PROPOSAL" ]] || die 2 "proposal_missing" "Applied proposal file does not exist."
      require_context; new_temp_dir; validate_proposal "$PROPOSAL"
      [[ "$(jq -r '.operation' "$PROPOSAL")" == "rollout" ]] || die 4 "rollback_precondition" "A rollback proposal can only reference an applied rollout proposal."
      PROJECT="$(jq -r '.context.project_id' "$PROPOSAL")"; ENVIRONMENT="$(jq -r '.context.environment.name' "$PROPOSAL")"
      FLAG="$(jq -r '.context.flag' "$PROPOSAL")"; EXPERIMENT="$(jq -r '.context.experiment_id' "$PROPOSAL")"
      [[ "$FLAGSMITH_API_URL" == "$(jq -r '.context.api_url' "$PROPOSAL")" ]] || die 6 "scope_mismatch" "API URL changed since the approved operation."
      collect_snapshot "$PROJECT" "$ENVIRONMENT" "$FLAG" "$EXPERIMENT" "$TMP_DIR/current.json" "current"
      key="$(jq -r '.release.candidate_key' "$PROPOSAL")"
      check_release_state "$TMP_DIR/current.json" "$key"
      jq -e --arg key "$key" --arg control "$(jq -r '.release.control_uuid' "$PROPOSAL")" \
        --arg candidate "$(jq -r '.release.candidate_uuid' "$PROPOSAL")" \
        --argjson target "$(jq -r '.to_candidate_percent' "$PROPOSAL")" \
        '.flag_state.variants[0].key == $key and .flag_state.variants[0].weight == $target and .feature.default_value == $control and .feature.variants[0].value == $candidate' \
        "$TMP_DIR/current.json" >/dev/null || die 6 "rollback_precondition" "Current state is not the previously approved rollout; inspect and propose from actual state."
      rollback_to="$(jq -r '.from_candidate_percent' "$PROPOSAL")"
      make_proposal "$TMP_DIR/current.json" "rollback" "$rollback_to" "rollback" "$REASON" "$IDENTITY" "$(jq -r '.proposal_sha256' "$PROPOSAL")" "$OUTPUT"
      jq -c '{status:"proposed",operation,context,from_candidate_percent,to_candidate_percent,decision,reason,proposal_sha256,original_proposal_sha256}' "$OUTPUT" ;;
    *) usage ;;
  esac
}

[[ $# -gt 0 ]] || usage
COMMAND="$1"; shift
parse_args "$COMMAND" "$@"
