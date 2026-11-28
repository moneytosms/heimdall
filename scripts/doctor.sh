#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/lib.sh"

failed=0
for bin in docker python3 uv pnpm; do
  if command -v "$bin" >/dev/null 2>&1; then
    case "$bin" in
      docker) version="$(docker --version 2>/dev/null || true)" ;;
      python3) version="$(python3 --version 2>/dev/null || true)" ;;
      uv) version="$(uv --version 2>/dev/null || true)" ;;
      pnpm) version="$(pnpm --version 2>/dev/null || true)" ;;
    esac
    printf 'OK  %s %s\n' "$bin" "$version"
  else
    printf 'ERR %s missing\n' "$bin"
    failed=1
  fi
done

if command -v docker >/dev/null 2>&1; then
  if docker info --format '{{.ServerVersion}}' >/dev/null 2>&1; then
    printf 'OK  Docker daemon reachable\n'
  else
    printf 'ERR Docker daemon unavailable\n'
    failed=1
  fi
  if compose_version="$(docker compose version --short 2>/dev/null)"; then
    printf 'OK  Docker Compose %s\n' "$compose_version"
  else
    printf 'ERR Docker Compose v2 unavailable\n'
    failed=1
  fi
fi

if command -v flagsmith >/dev/null 2>&1; then
  if cli_version="$(flagsmith --version 2>/dev/null)"; then
    printf 'INFO Flagsmith CLI %s\n' "$cli_version"
  else
    printf 'WARN Flagsmith CLI found but version check failed\n'
  fi
else
  printf 'INFO Flagsmith CLI not installed; CLI skill commands need v2.0.0\n'
fi

config_ready=0
case "${HEIMDALL_CONFIG_MODE:-file}" in
  file)
    if [[ -f "$ROOT/.env" ]]; then
      printf 'OK  Local config present (values hidden)\n'
      config_ready=1
    else
      printf 'ERR Local config missing; run make setup\n'
      failed=1
    fi
    ;;
  process)
    missing="$(process_config_missing)"
    if [[ -z "$missing" ]]; then
      printf 'OK  Process config present (values hidden)\n'
      config_ready=1
    else
      printf 'ERR Process config missing: %s (values hidden)\n' "$missing"
      failed=1
    fi
    ;;
  *)
    printf '%s\n' 'ERR HEIMDALL_CONFIG_MODE must be file or process'
    failed=1
    ;;
esac

for config in \
  "$HEIMDALL_WEB_PORT:3000:web web-dev" \
  "$HEIMDALL_API_PORT:8002:api api-dev" \
  "$FLAGSMITH_API_PORT:8000:flagsmith" \
  "$FLAGSMITH_TASK_PORT:8000:flagsmith-task-processor"; do
  port="${config%%:*}"
  rest="${config#*:}"
  target="${rest%%:*}"
  services="${rest#*:}"
  if port_is_free "$port"; then
    printf 'OK  127.0.0.1:%s available\n' "$port"
  elif read -r -a service_names <<< "$services" && project_owns_port "$port" "$target" "${service_names[@]}"; then
    printf 'OK  127.0.0.1:%s belongs to project %s\n' "$port" "$PROJECT"
  else
    case "$target" in
      3000) override=HEIMDALL_WEB_PORT ;;
      8002) override=HEIMDALL_API_PORT ;;
      8000) if [[ "$services" == flagsmith-task-processor ]]; then override=FLAGSMITH_TASK_PORT; else override=FLAGSMITH_API_PORT; fi ;;
    esac
    printf 'ERR 127.0.0.1:%s is occupied; leave it running and retry with %s=<free-loopback-port>\n' "$port" "$override"
    failed=1
  fi
done

if [[ "$config_ready" -eq 1 ]] && command -v docker >/dev/null 2>&1; then
  if compose config --quiet >/dev/null 2>&1; then
    printf 'OK  Compose configuration valid\n'
  else
    printf 'ERR Compose configuration invalid; values and raw output hidden\n'
    failed=1
  fi
fi

if [[ "$failed" -eq 0 ]]; then
  for service in flagsmith-db heimdall-db; do
    if service_healthy "$service"; then
      printf 'OK  %s healthy\n' "$service"
    else
      printf 'ERR %s is not healthy; start the stack and inspect make logs\n' "$service"
      failed=1
    fi
  done
fi

if [[ "$failed" -eq 0 ]]; then
  if bash "$ROOT/scripts/smoke.sh"; then
    printf 'OK  Stack, environment keys, warehouse and SDK checks passed\n'
  else
    failed=1
  fi
fi

exit "$failed"
