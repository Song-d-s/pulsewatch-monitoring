from datetime import timedelta
from unittest.mock import Mock

import httpx
import pytest

from app import models, worker
from app.database import SessionLocal
from app.schemas import MetricIn

url = "https://example.org/"


def create(client):
    return client.post("/api/v1/monitors", json={"name": "store", "target_url": url}).json()["id"]


def test_schedule(client, monkeypatch):
    mid = create(client)
    check = Mock(return_value=MetricIn(status_code=200, latency_ms=20))
    monkeypatch.setattr(worker, "probe", check)

    assert tick({"https://example.org/other"}) == 0
    assert tick({url}) == 1
    assert tick({url}) == 0
    expire()
    assert tick({url}) == 1
    client.patch(f"/api/v1/monitors/{mid}", json={"enabled": False})
    assert tick({url}) == 0
    assert check.call_count == 2


def test_failure_and_recovery(client, monkeypatch):
    create(client)
    monkeypatch.setattr(httpx.Client, "stream", Mock(side_effect=httpx.ConnectError("offline")))
    assert tick({url}) == 1
    row = client.get("/api/v1/overview").json()[0]
    assert row["state"] == "Down" and row["latest"]["status_code"] == 0
    expire()
    monkeypatch.setattr(worker, "probe", lambda _: MetricIn(status_code=204, latency_ms=10))
    assert tick({url}) == 1
    assert client.get("/api/v1/alerts?resolved=false").json() == []
    with SessionLocal() as db:
        for sample in db.query(models.Metric):
            sample.recorded_at -= timedelta(minutes=3)
        db.commit()
    assert client.get("/api/v1/overview").json()[0]["state"] == "Stale"


def test_changed_target_discards_sample(client, monkeypatch):
    mid = create(client)

    def change(_):
        client.patch(f"/api/v1/monitors/{mid}", json={"target_url": "https://example.org/new"})
        return MetricIn(status_code=200, latency_ms=100)

    monkeypatch.setattr(worker, "probe", change)
    assert tick({url}) == 0
    assert client.get("/api/v1/overview").json()[0]["state"] == "Waiting"


@pytest.mark.parametrize("bad", ["file:///test", "https://user:pass@example.org", url + "#part"])
def test_invalid_approval(bad):
    with pytest.raises(ValueError):
        worker.approved_url(bad)


def tick(approved):
    return sum(worker.perform(m, None) for m in worker.due(approved))


def expire():
    with SessionLocal() as db:
        db.query(models.Lease).update({"until": 0})
        db.commit()
