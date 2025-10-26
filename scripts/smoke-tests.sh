#!/usr/bin/env bash
set -euo pipefail

COMPOSE=${COMPOSE:-docker compose}
STACK=${STACK:-.}

$COMPOSE -f "$STACK/docker-compose.yml" ps

check_service() {
  local svc=$1
  local healthy
  healthy=$($COMPOSE -f "$STACK/docker-compose.yml" ps --format json "$svc" | jq -r '.[0].State.Health')
  if [[ "$healthy" != "healthy" ]]; then
    echo "Service $svc not healthy: $healthy" >&2
    exit 1
  fi
}

check_service opensearch
check_service logstash
check_service dashboards
check_service cloudflare-puller || true

curl -sSf http://localhost:9200/_cluster/health | jq '.status'

curl -sSf http://localhost:9200/_index_template | grep -q 'iis-logs-*'

curl -sSf http://localhost:9200/_plugins/_ism/policies | grep -q 'iis-logs-*'

echo "Smoke tests passed"
