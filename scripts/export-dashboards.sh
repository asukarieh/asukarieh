#!/usr/bin/env bash
set -euo pipefail

DASHBOARDS_URL="${DASHBOARDS_URL:-http://localhost:5601}"
OBJECTS=${1:-overview-dashboard,security-dashboard,errors-dashboard,edge-origin-dashboard}
OUTPUT=${2:-dashboards/export-$(date +%Y%m%d%H%M%S).ndjson}

curl -sS -XPOST "${DASHBOARDS_URL}/api/saved_objects/_export" \
  -H 'kbn-xsrf: true' \
  -H 'Content-Type: application/json' \
  -d "{\"objects\":$(jq -R -s 'split(",") | map({type: \"dashboard\", id: .})' <<< "$OBJECTS"),\"includeReferencesDeep\":true}" \
  -o "$OUTPUT"

echo "Exported dashboards to $OUTPUT"
