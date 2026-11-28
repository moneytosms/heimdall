#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
PROJECT="${HEIMDALL_COMPOSE_PROJECT:-heimdall-w1}"
HEIMDALL_WEB_PORT="${HEIMDALL_WEB_PORT:-3000}"
HEIMDALL_API_PORT="${HEIMDALL_API_PORT:-8002}"
FLAGSMITH_API_PORT="${FLAGSMITH_API_PORT:-8000}"
FLAGSMITH_TASK_PORT="${FLAGSMITH_TASK_PORT:-8001}"
export HEIMDALL_WEB_PORT HEIMDALL_API_PORT FLAGSMITH_API_PORT FLAGSMITH_TASK_PORT

fail() {
  printf 'ERROR: %s\n' "$*" >&2
  exit 1
}

require_bin() {
  command -v "$1" >/dev/null 2>&1 || fail "missing required command: $1"
}

compose() {
  docker compose --project-name "$PROJECT" --file "$ROOT/compose.yaml" "$@"
}

require_config() {
  require_bin docker
  [[ -f "$ROOT/.env" ]] || fail "local configuration missing; run make setup"
  compose config --quiet >/dev/null 2>&1 || fail "Compose configuration invalid; run make doctor (raw values hidden)"
}

require_build_filters() {
  [[ -f "$ROOT/backend/Dockerfile.dockerignore" ]] || fail "backend/Dockerfile.dockerignore must exclude ignored credentials from the root build context"
  [[ -f "$ROOT/apps/web/Dockerfile.dockerignore" ]] || fail "apps/web/Dockerfile.dockerignore must exclude ignored credentials from the root build context"
}

port_is_free() {
  python3 - "$1" <<'PY'
import socket
import sys

with socket.socket() as sock:
    sock.settimeout(0.2)
    sys.exit(0 if sock.connect_ex(("127.0.0.1", int(sys.argv[1]))) != 0 else 1)
PY
}

check_ports_free() {
  local profile="${1:-app}" service port target variable container mapping
  local -a ports services targets variables
  if [[ "$profile" == dev ]]; then
    ports=("$HEIMDALL_WEB_PORT" "$HEIMDALL_API_PORT" "$FLAGSMITH_API_PORT" "$FLAGSMITH_TASK_PORT")
    services=(web-dev api-dev flagsmith flagsmith-task-processor)
  else
    ports=("$HEIMDALL_WEB_PORT" "$HEIMDALL_API_PORT" "$FLAGSMITH_API_PORT" "$FLAGSMITH_TASK_PORT")
    services=(web api flagsmith flagsmith-task-processor)
  fi
  targets=(3000 8002 8000 8000)
  variables=(HEIMDALL_WEB_PORT HEIMDALL_API_PORT FLAGSMITH_API_PORT FLAGSMITH_TASK_PORT)
  for index in "${!ports[@]}"; do
    port="${ports[$index]}"
    service="${services[$index]}"
    target="${targets[$index]}"
    variable="${variables[$index]}"
    if port_is_free "$port"; then
      continue
    fi
    container="$(compose ps --quiet "$service" 2>/dev/null || true)"
    mapping=""
    if [[ -n "$container" ]]; then
      mapping="$(docker port "$container" "$target/tcp" 2>/dev/null || true)"
    fi
    if [[ "$mapping" == "127.0.0.1:$port" ]]; then
      continue
    fi
    fail "127.0.0.1:$port is occupied; leave it running and retry with ${variable}=<free-loopback-port>"
  done
}

http_status() {
  python3 - "$1" <<'PY'
import sys
import urllib.error
import urllib.request

try:
    with urllib.request.urlopen(sys.argv[1], timeout=3) as response:
        print(response.status)
except urllib.error.HTTPError as error:
    print(error.code)
except (urllib.error.URLError, TimeoutError, OSError):
    print("000")
PY
}

project_owns_port() {
  local port="$1" target="$2" service container mapping
  shift 2
  for service in "$@"; do
    container="$(compose ps --quiet "$service" 2>/dev/null || true)"
    [[ -n "$container" ]] || continue
    mapping="$(docker port "$container" "$target/tcp" 2>/dev/null || true)"
    [[ "$mapping" == "127.0.0.1:$port" ]] && return 0
  done
  return 1
}

service_healthy() {
  local service="$1" id="" health=""
  id="$(compose ps --quiet "$service" 2>/dev/null || true)"
  [[ -n "$id" ]] || return 1
  health="$(docker inspect --format '{{if .State.Health}}{{.State.Health.Status}}{{else}}missing{{end}}' "$id" 2>/dev/null || true)"
  [[ "$health" == healthy ]]
}

wait_for_http() {
  local url="$1" label="$2" status
  for _ in {1..90}; do
    status="$(http_status "$url")"
    [[ "$status" == 200 ]] && return 0
    sleep 2
  done
  fail "$label did not become healthy; inspect with make logs"
}

require_http() {
  local url="$1" label="$2" status
  status="$(http_status "$url")"
  [[ "$status" == 200 ]] || fail "$label returned HTTP $status"
  printf 'OK  %s returned HTTP 200\n' "$label"
}

wait_for_service_exit() {
  local service="$1" id="" state=""
  for _ in {1..90}; do
    id="$(compose ps --all --quiet "$service" 2>/dev/null || true)"
    if [[ -n "$id" ]]; then
      state="$(docker inspect --format '{{.State.Status}} {{.State.ExitCode}}' "$id" 2>/dev/null || true)"
      if [[ "$state" == "exited 0" ]]; then
        printf 'OK  %s completed successfully\n' "$service"
        return 0
      fi
      [[ "$state" == exited\ * ]] && fail "$service exited unsuccessfully; inspect with make logs SERVICE=$service"
    fi
    sleep 2
  done
  fail "$service did not complete; inspect with make logs SERVICE=$service"
}

check_flagsmith_experimentation() {
  python3 - "http://127.0.0.1:${FLAGSMITH_API_PORT}/version/" <<'PY'
import json
import sys
import urllib.error
import urllib.request

try:
    with urllib.request.urlopen(sys.argv[1], timeout=5) as response:
        version = json.load(response)
except (urllib.error.URLError, json.JSONDecodeError, TimeoutError):
    print("ERR Flagsmith version endpoint unavailable")
    sys.exit(1)

if not version.get("experimentation_enabled"):
    print("ERR Flagsmith experimentation is disabled")
    sys.exit(1)
print(f"OK  Flagsmith {version.get('version', 'version unknown')}; experimentation enabled")
PY
}

wait_for_flagsmith_experimentation() {
  for _ in {1..90}; do
    if check_flagsmith_experimentation >/dev/null 2>&1; then
      check_flagsmith_experimentation
      return 0
    fi
    sleep 2
  done
  fail "Flagsmith experimentation did not become available; inspect with make logs SERVICE=flagsmith"
}
