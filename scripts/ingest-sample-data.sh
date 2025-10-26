#!/usr/bin/env bash
set -euo pipefail

OPENSEARCH_URL="${OPENSEARCH_URL:-http://localhost:9200}"
AUTH_HEADER=()
if [[ -n "${OPENSEARCH_USER:-}" ]]; then
  AUTH_HEADER=(-u "$OPENSEARCH_USER:${OPENSEARCH_PASSWORD:-}")
fi

tmpdir=$(mktemp -d)
trap 'rm -rf "$tmpdir"' EXIT

iis_payload="$tmpdir/iis.ndjson"
cat >"$iis_payload" <<JSON
{"index":{"_index":"iis-logs-$(date +%Y.%m.%d)"}}
{"@timestamp":"2024-01-01T12:00:00Z","http":{"request":{"method":"GET"},"response":{"status_code":200,"bytes":512}},"client":{"ip":"203.0.113.10"},"url":{"path":"/","domain":"www.example.com"},"iis":{"site":"Default Web Site","computer_name":"WEB01"},"event":{"duration":1200000,"dataset":"iis.access","outcome":"success"},"user_agent":{"original":"Mozilla/5.0"}}
{"index":{"_index":"iis-logs-$(date +%Y.%m.%d)"}}
{"@timestamp":"2024-01-01T12:05:00Z","http":{"request":{"method":"GET"},"response":{"status_code":500,"bytes":1024}},"client":{"ip":"198.51.100.20"},"url":{"path":"/api","domain":"api.example.com"},"iis":{"site":"API","computer_name":"WEB02"},"event":{"duration":5000000,"dataset":"iis.access","outcome":"failure"},"user_agent":{"original":"curl/7.77"}}
JSON

cf_payload="$tmpdir/cf.ndjson"
cat >"$cf_payload" <<JSON
{"index":{"_index":"cf-logs-$(date +%Y.%m.%d)"}}
{"@timestamp":"2024-01-01T12:00:00Z","client":{"ip":"192.0.2.50"},"edge":{"response":{"status_code":200,"bytes":2048}},"url":{"path":"/","domain":"www.example.com"},"cf":{"waf_action":"allow","bot_score":12,"cache_status":"HIT"},"event":{"dataset":"cloudflare.http","duration":900000},"user_agent":{"original":"Mozilla/5.0"}}
{"index":{"_index":"cf-logs-$(date +%Y.%m.%d)"}}
{"@timestamp":"2024-01-01T12:05:00Z","client":{"ip":"192.0.2.51"},"edge":{"response":{"status_code":403,"bytes":512}},"url":{"path":"/login","domain":"www.example.com"},"cf":{"waf_action":"block","bot_score":90,"cache_status":"MISS"},"event":{"dataset":"cloudflare.http","duration":1100000},"user_agent":{"original":"BadBot/1.0"}}
JSON

curl -sS -H 'Content-Type: application/x-ndjson' "${AUTH_HEADER[@]}" -XPOST "$OPENSEARCH_URL/_bulk?refresh=true" --data-binary @"$iis_payload"
echo "Seeded IIS sample data"

curl -sS -H 'Content-Type: application/x-ndjson' "${AUTH_HEADER[@]}" -XPOST "$OPENSEARCH_URL/_bulk?refresh=true" --data-binary @"$cf_payload"
echo "Seeded Cloudflare sample data"
