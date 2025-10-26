# IIS & Cloudflare Log Analytics Stack

End-to-end, self-hosted analytics stack for aggregating IIS and Cloudflare Enterprise HTTP request logs on Ubuntu 24.04 LTS using fully open-source components: OpenSearch, OpenSearch Dashboards, Logstash OSS, Filebeat, and a custom Cloudflare log puller.

## Repository layout
```
/docker-compose.yml           # Orchestrates OpenSearch, Dashboards, Logstash, Cloudflare puller
/.env.example                 # Copy to .env and adjust per environment
/opensearch/                  # Single-node configuration, ILM policies, index templates
/logstash/pipeline/           # Ingestion pipelines for Beats + Cloudflare JSON
/cloudflare-puller/           # Python puller, Dockerfile, unit tests, systemd unit
/windows/                     # Filebeat deployment helpers for IIS hosts
/dashboards/                  # Pre-built Dashboards saved objects (ndjson)
/alerts/                      # OpenSearch Alerting monitor definitions
/scripts/                     # Bootstrap helpers, sample-data ingest, smoke tests
```

## Prerequisites (Ubuntu 24.04 LTS)
1. Install Docker Engine & Compose plugin:
   ```bash
   sudo apt-get update
   sudo apt-get install -y ca-certificates curl gnupg
   sudo install -m 0755 -d /etc/apt/keyrings
   curl -fsSL https://download.docker.com/linux/ubuntu/gpg | sudo gpg --dearmor -o /etc/apt/keyrings/docker.gpg
   echo "deb [arch=$(dpkg --print-architecture) signed-by=/etc/apt/keyrings/docker.gpg] https://download.docker.com/linux/ubuntu $(lsb_release -cs) stable" | sudo tee /etc/apt/sources.list.d/docker.list > /dev/null
   sudo apt-get update
   sudo apt-get install -y docker-ce docker-ce-cli containerd.io docker-buildx-plugin docker-compose-plugin jq
   sudo usermod -aG docker $USER
   newgrp docker
   ```

2. Clone this repository and move into it.

## Quick start
1. Copy environment template and update values:
   ```bash
   cp .env.example .env
   nano .env
   ```
   Set:
   * `CLOUDFLARE_API_TOKEN` – Cloudflare API token with Logpull access.
   * `CLOUDFLARE_ZONE_IDS` – Comma list of zone IDs (optionally `zone_id:label`).
   * `LOGSTASH_HOST` / `LOGSTASH_TCP_PORT` – Cloudflare puller to Logstash TCP input (default 5045).
   * ILM retention days, alert thresholds as needed.

2. Start the stack:
   ```bash
   docker compose up -d
   ```

3. Verify health (all should be `healthy`):
   ```bash
   docker compose ps
   scripts/smoke-tests.sh
   ```

4. Bootstrap OpenSearch templates & ILM (idempotent):
   ```bash
   ./scripts/bootstrap-opensearch.sh
   ```

5. Import dashboards:
   ```bash
   curl -sS -XPOST http://localhost:5601/api/saved_objects/_import \
     -H 'kbn-xsrf: true' \
     --form file=@dashboards/iis-and-cloudflare.ndjson
   ```
   > Alternatively use OpenSearch Dashboards UI → Stack Management → Saved Objects → Import.

6. Seed sample documents for validation (optional):
   ```bash
   ./scripts/ingest-sample-data.sh
   ```
   Confirm indices exist: `curl -s http://localhost:9200/_cat/indices/iis-logs*,cf-logs*?v`.

7. Deploy Filebeat on a pilot IIS VM:
   ```powershell
   # Run from elevated PowerShell on the IIS host
   iex "(New-Object Net.WebClient).DownloadString('https://your-git-host/windows/Install-Filebeat.ps1')"
   .\Install-Filebeat.ps1 -LogstashHost <ubuntu_vm_ip> -LogstashPort 5044 -SiteName 'ProdSite'
   ```
   Within ~2 minutes you should see events in OpenSearch Dashboards → Discover (data view `iis-logs-*`).

8. Cloudflare puller: ensure `.env` includes the token and zones, then restart puller if needed:
   ```bash
   docker compose restart cloudflare-puller
   docker compose logs -f cloudflare-puller
   ```
   When the first polling window completes you should observe documents under `cf-logs-*`.

9. Alerts: import via Dev Tools in Dashboards (or `curl` with environment substitution):
   ```bash
   export $(grep ^ALERT .env | xargs)
   envsubst < alerts/opensearch-alerts.json | \
     curl -sS -XPOST http://localhost:9200/_plugins/_alerting/monitors/_bulk -H 'Content-Type: application/json' --data-binary @-
   ```
   Replace `__REPLACE_WITH_DESTINATION__` inside the file with your email/webhook destination IDs first (Dashboards → Alerting → Destinations).

10. Acceptance tests / cleanup:
    * Run `scripts/smoke-tests.sh`.
    * To tear down everything: `docker compose down -v`.

## Cloudflare puller details
- Containerized Python app polls the Logpull API for each zone on a configurable interval (`PULL_INTERVAL_SEC`, default 300).
- First run backfills `SINCE_MINUTES` (default 60) and overlaps windows by 5 seconds to avoid gaps.
- Env vars:
  | Variable | Default | Notes |
  | --- | --- | --- |
  | `CLOUDFLARE_API_TOKEN` | – | Required, bearer token. |
  | `CLOUDFLARE_ZONE_IDS` | – | Comma-separated zone IDs, optionally `zone:name`. |
  | `LOGSTASH_HOST` / `LOGSTASH_TCP_PORT` | `logstash` / `5045` | Sends NDJSON via TCP to Logstash `tcp` input. |
  | `PULL_INTERVAL_SEC` | `300` | Poll cadence. |
  | `SINCE_MINUTES` | `60` | Initial backfill window. |
  | `DRY_RUN` | `false` | If `true`, print to stdout instead of shipping. |
  | `CONFIG_FILE` | – | Optional YAML with additional zones (see `cloudflare-puller/config.example.yaml`). |
- Structured JSON logging, built-in `/health` endpoint on `8080` (used by Docker healthcheck).
- Unit tests cover scheduling window logic (run `docker compose run --rm cloudflare-puller pytest`).
- Standalone deployment: use `cloudflare-puller/systemd/cloudflare-puller.service` + `/etc/default/cloudflare-puller` env file.

## Log ingestion pipeline
- `Filebeat` ships IIS W3C logs via Beats protocol → `Logstash` `beats` input.
- Custom Grok parsing normalizes to ECS-like fields (`client.ip`, `http.response.status_code`, `event.duration`, etc.).
- Cloudflare puller emits JSON over TCP to Logstash `tcp` input; filter stage maps fields (`cf.waf_action`, `edge.response.status_code`, `bot_score`).
- Output plugin sends to OpenSearch indices `iis-logs-%{+YYYY.MM.dd}` and `cf-logs-%{+YYYY.MM.dd}` with retry/backoff and DLQ (`logstash/dlq`).

## Dashboards & Analytics
- Import `dashboards/iis-and-cloudflare.ndjson` for four dashboards: Overview, Security & Threats, Error Trends, Edge vs Origin.
- Each dashboard contains Vega-powered panels (traffic, latency percentiles, top IPs, WAF actions, edge/origin comparison).
- Use `scripts/export-dashboards.sh` to back up customized dashboards:
  ```bash
  scripts/export-dashboards.sh "overview-dashboard,security-dashboard" backups/dashboards-$(date +%F).ndjson
  ```

## Alerts & Destinations
- Alert monitors defined in `alerts/opensearch-alerts.json`:
  * **Traffic Spike** – per-site volume threshold (`ALERT_TRAFFIC_SPIKE_PER_MINUTE`).
  * **403/429 Surge** – error percentage on Cloudflare edge.
  * **5xx Surge** – origin failures.
  * **Bot Score Spike** – elevated bot score with minimum request volume.
  * **Single IP Burst** – unique paths per IP.
- Before importing, configure alert destinations (email/Slack/Teams webhook) in Dashboards → Alerting → Destinations. Replace placeholder IDs in the JSON or use find/replace after import.
- After import, trigger a dry run by lowering thresholds temporarily and confirming notifications.

## Security hardening
- **OpenSearch**: enable security plugin and TLS
  ```bash
  docker compose down
  # Edit docker-compose.yml → remove plugins.security.disabled, mount certificates
  # Update opensearch/opensearch.yml with TLS settings
  docker compose up -d
  ```
- **Dashboards**: enable security plugin, set `OPENSEARCH_USERNAME`, `OPENSEARCH_PASSWORD`, configure reverse proxy/HTTPS.
- **Logstash <-> Beats**: uncomment TLS stanza in `logstash/pipeline/01-input-beats.conf`, distribute CA cert to IIS hosts, enable TLS in `filebeat.yml` (script flag `-UseTLS`).
- **Network**: restrict ports via Azure NSG, allow only management IPs to `5601` and `5044/5045`.

## Operations guidance
- **Retention**: adjust `.env` (`IIS_ILM_HOT_DAYS`, `CF_ILM_HOT_DAYS`) then rerun `scripts/bootstrap-opensearch.sh`.
- **Scaling**: estimate daily data volume (IIS + Cloudflare) to size OpenSearch disk; set `OPENSEARCH_JAVA_HEAP` (50% of VM RAM, max 31G) and `LOGSTASH_JAVA_OPTS`.
- **Shard tuning**: default `1` shard, `0` replicas; increase once cluster expands.
- **Backups**: use OpenSearch snapshots (local disk/Azure blob via repository-s3 plugin) – documentation in OpenSearch.
- **Updating containers**: bump versions in `.env`, `docker compose pull`, `docker compose up -d`.

## Troubleshooting
| Symptom | Action |
| --- | --- |
| Logstash rejecting events | Inspect `logstash/dlq/*.log`; fix mappings or adjust templates. |
| Dashboards import fails | Ensure stack is up, use `curl` command above, check Dashboards logs (`docker compose logs dashboards`). |
| Beats not connecting | Verify port 5044 reachable, TLS certs match, `filebeat test output`. |
| Cloudflare rate limits | Increase `PULL_INTERVAL_SEC`, reduce `SINCE_MINUTES`, watch puller logs for 429 warnings. |
| Mapping conflicts | Re-run `scripts/bootstrap-opensearch.sh`, drop problematic index if needed. |

## Sample queries (copy-paste in Dashboards → Discover or Dev Tools)
- 403 spike by site (last 15m):
  ```kuery
  cf-logs-* AND http.response.status_code:403 | stats count() by url.domain
  ```
- Top 10 IPs by unique paths (last 5m):
  ```json
  POST cf-logs-*/_search
  {
    "size": 0,
    "query": {
      "range": {"@timestamp": {"gte": "now-5m"}}
    },
    "aggs": {
      "top_ips": {
        "terms": {"field": "client.ip", "size": 10},
        "aggs": {
          "unique_paths": {"cardinality": {"field": "url.path.keyword"}}
        }
      }
    }
  }
  ```
- WAF block/challenge trend vs origin 5xx:
  ```json
  POST cf-logs-*/_search
  {
    "size": 0,
    "query": {"range": {"@timestamp": {"gte": "now-1h"}}},
    "aggs": {
      "per_interval": {
        "date_histogram": {"field": "@timestamp", "fixed_interval": "5m"},
        "aggs": {
          "waf_blocks": {"filter": {"terms": {"cf.waf_action": ["block", "challenge"]}}},
          "origin_5xx": {
            "filter": {
              "range": {"edge.response.status_code": {"gte": 500}}
            }
          }
        }
      }
    }
  }
  ```

## Testing & quality
- `docker compose run --rm cloudflare-puller pytest` – unit tests for puller window logic.
- `scripts/smoke-tests.sh` – validates container health, template/ILM installation.
- `scripts/ingest-sample-data.sh` – ensures mappings accept representative data.

## Cleanup
```bash
docker compose down -v
rm -rf opensearch-data/ logstash/dlq/*
```

## Support matrix
- Ubuntu 24.04 LTS VM (4 vCPU / 16 GB RAM recommended).
- ~50 dedicated IIS VMs + 2 shared IIS servers via Filebeat.
- Cloudflare Enterprise zones via Logpull API (no paid sinks).
