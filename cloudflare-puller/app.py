#!/usr/bin/env python3
import datetime as dt
import json
import logging
import os
import socket
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Dict, List, Optional

import requests
from pythonjsonlogger import jsonlogger
from tenacity import retry, retry_if_exception_type, stop_after_attempt, wait_exponential

try:
    import yaml  # type: ignore
except ImportError:  # pragma: no cover
    yaml = None

LOG = logging.getLogger("cloudflare_puller")


class HealthHandler(BaseHTTPRequestHandler):
    server_version = "cloudflare-puller"

    def do_GET(self) -> None:  # noqa: N802
        if self.path != "/health":
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        body = json.dumps({"status": "ok", "timestamp": dt.datetime.now(dt.timezone.utc).isoformat()}).encode("utf-8")
        self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:  # noqa: A003
        return


def configure_logging(log_level: str = "INFO") -> None:
    handler = logging.StreamHandler()
    formatter = jsonlogger.JsonFormatter("%(asctime)s %(name)s %(levelname)s %(message)s")
    handler.setFormatter(formatter)
    root = logging.getLogger()
    root.setLevel(log_level.upper())
    root.addHandler(handler)


@dataclass
class ZoneState:
    zone_id: str
    name: Optional[str] = None
    next_start: Optional[dt.datetime] = None


@dataclass
class PullerConfig:
    api_token: str
    zones: List[ZoneState]
    pull_interval: dt.timedelta
    since: dt.timedelta
    logstash_host: str
    logstash_port: int
    dry_run: bool = False
    fields: List[str] = field(default_factory=list)
    overlap: dt.timedelta = field(default=dt.timedelta(seconds=5))


class CloudflareAPIError(Exception):
    pass


class CloudflarePuller:
    def __init__(self, config: PullerConfig) -> None:
        self.config = config
        self.session = requests.Session()
        self.session.headers.update({
            "Authorization": f"Bearer {config.api_token}",
            "User-Agent": "cloudflare-puller/1.0",
        })
        self._state: Dict[str, ZoneState] = {zone.zone_id: zone for zone in config.zones}

    def run_forever(self) -> None:
        while True:
            cycle_started = dt.datetime.now(dt.timezone.utc)
            for zone in self.config.zones:
                try:
                    events = self.pull_zone(zone)
                    if events:
                        LOG.info(
                            "pulled_zone",
                            extra={
                                "zone_id": zone.zone_id,
                                "count": len(events),
                                "since": events[0].get("EdgeStartTimestamp"),
                                "until": events[-1].get("EdgeStartTimestamp"),
                            },
                        )
                        self.emit(events)
                    else:
                        LOG.debug("no_events", extra={"zone_id": zone.zone_id})
                except Exception as exc:  # noqa: BLE001
                    LOG.exception("zone_pull_failed", extra={"zone_id": zone.zone_id, "error": str(exc)})
            elapsed = dt.datetime.now(dt.timezone.utc) - cycle_started
            sleep_for = max(self.config.pull_interval - elapsed, dt.timedelta(seconds=0))
            if sleep_for.total_seconds() > 0:
                LOG.debug("sleeping", extra={"seconds": sleep_for.total_seconds()})
                time.sleep(sleep_for.total_seconds())

    def emit(self, events: List[Dict[str, object]]) -> None:
        if self.config.dry_run:
            for event in events:
                print(json.dumps(event))
            return

        payload = "\n".join(json.dumps(event) for event in events) + "\n"
        with socket.create_connection((self.config.logstash_host, self.config.logstash_port), timeout=10) as sock:
            sock.sendall(payload.encode("utf-8"))

    def pull_zone(self, zone: ZoneState) -> List[Dict[str, object]]:
        end_time = dt.datetime.now(dt.timezone.utc)
        start_time = zone.next_start or (end_time - self.config.since)
        if start_time > end_time:
            start_time = end_time - dt.timedelta(seconds=10)
        zone.next_start = end_time - self.config.overlap

        data = self._fetch(zone.zone_id, start_time, end_time)
        events: List[Dict[str, object]] = []
        for line in data.splitlines():
            if not line.strip():
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError as exc:  # pragma: no cover - guard
                LOG.warning("json_decode_failed", extra={"zone_id": zone.zone_id, "error": str(exc)})
                continue
            event.setdefault("cf_zone_id", zone.zone_id)
            if zone.name:
                event.setdefault("cf_zone_name", zone.name)
            events.append(event)
        return events

    @retry(
        wait=wait_exponential(multiplier=2, min=2, max=60),
        stop=stop_after_attempt(5),
        retry=retry_if_exception_type(CloudflareAPIError),
        reraise=True,
    )
    def _fetch(self, zone_id: str, start: dt.datetime, end: dt.datetime) -> str:
        params = {
            "start": start.strftime("%Y-%m-%dT%H:%M:%SZ"),
            "end": end.strftime("%Y-%m-%dT%H:%M:%SZ"),
        }
        if self.config.fields:
            params["fields"] = ",".join(self.config.fields)

        url = f"https://api.cloudflare.com/client/v4/zones/{zone_id}/logs/received"
        response = self.session.get(url, params=params, timeout=60)
        if response.status_code == 429:
            LOG.warning("rate_limited", extra={"zone_id": zone_id})
            raise CloudflareAPIError("Rate limited by Cloudflare")
        if response.status_code >= 500:
            LOG.warning("server_error", extra={"zone_id": zone_id, "status": response.status_code})
            raise CloudflareAPIError(f"Cloudflare server error {response.status_code}")
        if not response.ok:
            raise CloudflareAPIError(f"Unexpected response {response.status_code}: {response.text}")
        return response.text


def load_config_from_env() -> PullerConfig:
    token = os.getenv("CLOUDFLARE_API_TOKEN")
    if not token:
        raise ValueError("CLOUDFLARE_API_TOKEN is required")

    zones: List[ZoneState] = []
    zone_env = os.getenv("CLOUDFLARE_ZONE_IDS", "")
    for raw in [z.strip() for z in zone_env.split(",") if z.strip()]:
        if ":" in raw:
            zone_id, name = raw.split(":", 1)
            zones.append(ZoneState(zone_id=zone_id.strip(), name=name.strip()))
        else:
            zones.append(ZoneState(zone_id=raw))

    config_path = os.getenv("CONFIG_FILE")
    if config_path and yaml:
        with open(config_path, "r", encoding="utf-8") as handle:
            yaml_doc = yaml.safe_load(handle)
        for zone in yaml_doc.get("zones", []):
            zones.append(ZoneState(zone_id=zone["id"], name=zone.get("name")))

    if not zones:
        raise ValueError("At least one zone id must be provided")

    pull_interval_seconds = int(os.getenv("PULL_INTERVAL_SEC", "300"))
    since_minutes = int(os.getenv("SINCE_MINUTES", "60"))
    logstash_host = os.getenv("LOGSTASH_HOST", "logstash")
    logstash_port = int(os.getenv("LOGSTASH_PORT", "5045"))
    dry_run = os.getenv("DRY_RUN", "false").lower() == "true"

    fields = [
        "ClientIP",
        "EdgeStartTimestamp",
        "EdgeResponseStatus",
        "RayID",
        "ClientRequestHost",
        "ClientRequestMethod",
        "ClientRequestURI",
        "EdgeResponseBytes",
        "CacheCacheStatus",
        "CacheStatus",
        "EdgePathingOp",
        "EdgePathingSrc",
        "OriginIP",
        "WAFAction",
        "BotScore",
        "UserAgent",
        "EdgeTimeToFirstByteMs",
    ]

    return PullerConfig(
        api_token=token,
        zones=zones,
        pull_interval=dt.timedelta(seconds=pull_interval_seconds),
        since=dt.timedelta(minutes=since_minutes),
        logstash_host=logstash_host,
        logstash_port=logstash_port,
        dry_run=dry_run,
        fields=fields,
    )


def start_health_server() -> HTTPServer:
    server = HTTPServer(("0.0.0.0", 8080), HealthHandler)

    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server


def main() -> None:
    configure_logging(os.getenv("LOG_LEVEL", "INFO"))
    start_health_server()
    config = load_config_from_env()
    puller = CloudflarePuller(config)
    puller.run_forever()


if __name__ == "__main__":
    main()
