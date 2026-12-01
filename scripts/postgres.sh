#!/usr/bin/env bash
# One rootless local database; no daemon, host installation or public listener.
set -euo pipefail
cd "$(dirname "$0")/.."
if [[ ! -f .env.db ]]; then
  echo 'Create a private .env.db from .env.example first.' >&2
  exit 1
fi
set -a
source .env.db
set +a
image='docker.io/pgvector/pgvector@sha256:a5b06db72c44033b10fde7f303aad2a543e87a314dd6c2a680848067defd3760'
name='contract-intelligence-postgres'
case "${1:-status}" in
  start)
    if podman container exists "$name"; then
      label=$(podman inspect --format '{{index .Config.Labels "project"}}' "$name")
      [[ "$label" == 'contract-intelligence' ]] || { echo 'Container name belongs to another project.' >&2; exit 1; }
      podman start "$name"
    else
      podman run --detach --name "$name" --label project=contract-intelligence \
        --publish 127.0.0.1:55432:5432 \
        --env POSTGRES_USER --env POSTGRES_DB --env POSTGRES_PASSWORD \
        --volume contract-intelligence-pgdata:/var/lib/postgresql \
        --health-cmd 'pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB"' \
        --health-interval 5s --health-retries 10 "$image"
    fi
    ready=false
    for attempt in {1..30}; do
      if podman exec "$name" pg_isready -U "$POSTGRES_USER" -d "$POSTGRES_DB" >/dev/null 2>&1; then
        ready=true
        break
      fi
      sleep 1
    done
    [[ "$ready" == true ]] || { echo 'PostgreSQL did not become ready within 30 seconds.' >&2; exit 1; }
    echo 'PostgreSQL is ready on 127.0.0.1:55432.'
    ;;
  status) podman ps --filter "name=^${name}$" --format '{{.Names}} {{.Status}} {{.Ports}}' ;;
  stop) podman stop "$name" ;;
  *) echo 'Usage: bash scripts/postgres.sh {start|status|stop}' >&2; exit 2 ;;
esac
