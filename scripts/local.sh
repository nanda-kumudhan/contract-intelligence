#!/usr/bin/env bash
# Rootless local Compose workflow. No system service or socket permission changes.
set -euo pipefail
cd "$(dirname "$0")/.."
python3 scripts/init_db_env.py >&2
mkdir -p data .cache/huggingface
# Podman 6.2/crun 1.31 exec cannot lower the inherited OOM adjustment.
# Pass the current value explicitly; do not alter host settings or privileges.
export CI_CONTAINER_OOM_SCORE_ADJ="$(cat /proc/self/oom_score_adj)"
podman volume exists contract-intelligence-pgdata || podman volume create contract-intelligence-pgdata >/dev/null
export PODMAN_COMPOSE_PROVIDER="${PODMAN_COMPOSE_PROVIDER:-/usr/libexec/docker/cli-plugins/docker-compose}"
if [[ ! -x "$PODMAN_COMPOSE_PROVIDER" ]]; then
  export PODMAN_COMPOSE_PROVIDER="$(command -v docker-compose)"
fi
if [[ -z "${DOCKER_HOST:-}" ]]; then
  export DOCKER_HOST="unix://$PWD/.cache/compose-podman.sock"
  if ! curl --fail --silent --unix-socket .cache/compose-podman.sock http://localhost/_ping >/dev/null 2>&1; then
    rm -f .cache/compose-podman.sock
    (umask 077; nohup podman system service --time=0 "$DOCKER_HOST" >.cache/compose-service.log 2>&1 &)
    for attempt in {1..30}; do
      curl --fail --silent --unix-socket .cache/compose-podman.sock http://localhost/_ping >/dev/null 2>&1 && break
      sleep 0.1
    done
  fi
fi
podman compose --env-file .env.db config --quiet
case "${1:-status}" in
  up)
    podman build --tag localhost/contract-intelligence:local --file Containerfile .
    if [[ "$(podman ps --filter name='^contract-intelligence-postgres$' --format '{{.Names}}')" == 'contract-intelligence-postgres' ]]; then
      echo 'Stopping the standalone database before Compose reuses its persistent volume.'
      podman stop contract-intelligence-postgres
    fi
    podman compose --env-file .env.db up --detach --no-build --wait
    echo 'Application: http://127.0.0.1:8080'
    ;;
  down) podman compose --env-file .env.db down ;;
  status) podman compose --env-file .env.db ps ;;
  exec) shift; podman compose --env-file .env.db exec -T app "$@" ;;
  *) echo 'Usage: bash scripts/local.sh {up|down|status|exec COMMAND...}' >&2; exit 2 ;;
esac
