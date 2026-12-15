#!/usr/bin/env bash
# Starts Postgres, Redis and Weaviate from docker-compose.yaml and waits until each one really answers.
# Used by ci.yaml and evals.yaml. Needs VAULT_DIR in the environment.
set -euo pipefail

touch .env  # compose insists the file exists; the real settings come from the workflow's env block
mkdir -p "$VAULT_DIR"

# pulling from the Weaviate registry sometimes times out on a runner ("TLS handshake timeout"): try the pull a few times before giving up
for attempt in 1 2 3 4; do
  docker compose pull postgres redis weaviate && break
  [ "$attempt" = 4 ] && { echo "could not pull the images"; exit 1; }
  echo "pull failed (attempt $attempt), trying again in $((attempt * 10))s"
  sleep $((attempt * 10))
done
docker compose up -d postgres redis weaviate

wait_for() {  # wait_for NAME COMMAND...: tries for 90 seconds, then prints what the container said and fails
  local name=$1; shift
  for i in $(seq 1 45); do
    if "$@" >/dev/null 2>&1; then echo "$name ready after $((i * 2))s"; return 0; fi
    sleep 2
  done
  echo "$name did not become ready"
  docker compose ps
  docker compose logs --tail 50 "$name"
  return 1
}

# -h 127.0.0.1: while the image sets itself up, Postgres runs a temporary server that only listens on a socket and already says "ready"
wait_for postgres docker compose exec -T postgres pg_isready -h 127.0.0.1 -U jarvis
wait_for redis docker compose exec -T redis redis-cli ping
wait_for weaviate curl -sf http://localhost:8080/v1/.well-known/ready
