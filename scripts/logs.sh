#!/usr/bin/env bash
set -euo pipefail
source "$(dirname "$0")/lib.sh"
require_config

service="${SERVICE:-}"
case "$service" in
  "") ;;
  api) set -- api api-dev ;;
  worker) set -- worker worker-dev ;;
  web) set -- web web-dev ;;
  *) set -- "$service" ;;
esac

compose logs --tail=100 --follow "$@"
