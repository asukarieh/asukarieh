#!/usr/bin/env bash
set -euo pipefail

OPENSEARCH_URL="${OPENSEARCH_URL:-http://localhost:9200}"
IIS_DAYS="${IIS_ILM_HOT_DAYS:-30}"
CF_DAYS="${CF_ILM_HOT_DAYS:-14}"

apply_json() {
  local endpoint=$1
  local file=$2
  local tmp
  tmp=$(mktemp)
  cp "$file" "$tmp"
  sed -i "s/\${IIS_ILM_HOT_DAYS}/$IIS_DAYS/g" "$tmp"
  sed -i "s/\${CF_ILM_HOT_DAYS}/$CF_DAYS/g" "$tmp"
  curl -sS -H 'Content-Type: application/json' -XPUT "$OPENSEARCH_URL/$endpoint" --data-binary @"$tmp"
  rm -f "$tmp"
}

apply_json "_plugins/_ism/policies/iis-logs-policy" "opensearch/ilm/iis-ilm.json"
apply_json "_plugins/_ism/policies/cf-logs-policy" "opensearch/ilm/cf-ilm.json"

curl -sS -H 'Content-Type: application/json' -XPUT "$OPENSEARCH_URL/_index_template/iis-logs-template" --data-binary @opensearch/templates/iis-template.json
curl -sS -H 'Content-Type: application/json' -XPUT "$OPENSEARCH_URL/_index_template/cf-logs-template" --data-binary @opensearch/templates/cf-template.json

echo "OpenSearch policies and templates applied"
