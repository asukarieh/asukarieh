import datetime as dt

import pytest

from app import CloudflarePuller, PullerConfig, ZoneState


class DummyConfig(PullerConfig):
    pass


def build_config():
    return PullerConfig(
        api_token="token",
        zones=[ZoneState(zone_id="zone")],
        pull_interval=dt.timedelta(seconds=60),
        since=dt.timedelta(minutes=5),
        logstash_host="localhost",
        logstash_port=5045,
        dry_run=True,
        fields=[],
        overlap=dt.timedelta(seconds=5),
    )


def test_initial_window_sets_next_start(monkeypatch):
    cfg = build_config()
    puller = CloudflarePuller(cfg)

    now = dt.datetime(2024, 1, 1, 12, 0, tzinfo=dt.timezone.utc)
    monkeypatch.setattr("app.dt", dt)

    def fake_fetch(zone_id, start, end):
        assert zone_id == "zone"
        assert end == now
        assert start == now - dt.timedelta(minutes=5)
        return "{}\n"

    monkeypatch.setattr(puller, "_fetch", fake_fetch)
    events = puller.pull_zone(cfg.zones[0])
    assert events == []
    assert cfg.zones[0].next_start == now - dt.timedelta(seconds=5)


def test_subsequent_window_uses_next_start(monkeypatch):
    cfg = build_config()
    puller = CloudflarePuller(cfg)
    zone = cfg.zones[0]
    original_next = dt.datetime(2024, 1, 1, 11, 59, tzinfo=dt.timezone.utc)
    zone.next_start = original_next

    now = dt.datetime(2024, 1, 1, 12, 0, tzinfo=dt.timezone.utc)
    monkeypatch.setattr("app.dt", dt)

    calls = {}

    def fake_fetch(zone_id, start, end):
        calls["start"] = start
        calls["end"] = end
        return "{}\n{}\n"

    monkeypatch.setattr(puller, "_fetch", fake_fetch)
    puller.pull_zone(zone)
    assert calls["start"] == original_next
    assert calls["end"] == now
    assert zone.next_start == now - dt.timedelta(seconds=5)


if __name__ == "__main__":
    pytest.main([__file__])
