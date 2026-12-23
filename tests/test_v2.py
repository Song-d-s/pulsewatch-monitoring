import csv
import io
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from unittest.mock import MagicMock, Mock

import httpx
import pyotp
import pytest
from cryptography.fernet import Fernet

from app import models, notify, probes, worker
from app.config import settings
from app.database import SessionLocal

base = "/api/v1"
url = "https://test.example/"


def add(c, name="shop"):
    return c.post(base + "/monitors", json={"name": name, "target_url": url}).json()["id"]


def push(c, mid, code=503, ms=40):
    r = c.post(f"{base}/monitors/{mid}/metrics", json={"status_code": code, "latency_ms": ms})
    assert r.status_code == 201


@pytest.fixture()
def encrypted(monkeypatch):
    monkeypatch.setattr(settings, "encryption_key", Fernet.generate_key().decode())


def test_auth(client, encrypted, monkeypatch):
    path = base + "/admin/users"
    assert client.get(path, headers={"X-API-Key": ""}).status_code == 401
    key = client.post(path, json={"name": "reader", "role": "viewer"}).json()
    h = {"X-API-Key": key["api_key"]}
    assert client.get(base + "/overview", headers=h).status_code == 200
    assert client.post(base + "/monitors", json={}, headers=h).status_code == 403
    assert client.get(path, headers=h).status_code == 403
    assert client.post(path, json={"name": "reader", "role": "viewer"}).status_code == 409
    assert client.get(path).json()[0]["name"] == "reader"
    assert client.delete(path + "/" + str(key["id"])).status_code == 200
    assert client.get(base + "/overview", headers=h).status_code == 401
    assert client.delete(path + "/900").status_code == 404
    user = client.post(path, json={"name": "operator", "role": "editor", "totp": True}).json()
    h = {"X-API-Key": user["api_key"]}
    assert client.get(base + "/overview", headers=h).status_code == 401
    h["X-OTP"] = pyotp.TOTP(user["totp_seed"]).now()
    assert client.get(base + "/overview", headers=h).status_code == 200
    assert client.get(base + "/overview", headers=h).status_code == 401
    assert client.get(base + "/admin/audit").json()
    monkeypatch.setattr(settings, "api_key", None)
    assert client.get(base + "/overview").status_code == 401
    monkeypatch.setattr(settings, "rate_limit", 1)
    assert client.get(base + "/overview").status_code == 429


def test_delivery(client, encrypted, monkeypatch):
    monkeypatch.setattr(settings, "confirmations", 2)
    notify.configure(json.dumps([{"kind": "webhook", "url": url, "repeat_minutes": 1}]))
    mid = add(client)
    push(client, mid)
    assert not client.get(base + "/alerts").json()
    push(client, mid)
    post = Mock()
    monkeypatch.setattr(httpx, "post", post)
    notify.dispatch()
    assert "Opened" in post.call_args.kwargs["json"]["text"]
    with SessionLocal() as db:
        assert url not in db.query(models.Channel).one().encrypted
        delivery = db.query(models.Delivery).one()
        assert delivery.body.startswith("Reminder")
        delivery.due = 0
        db.commit()
    post.side_effect = OSError()
    notify.dispatch()
    with SessionLocal() as db:
        assert db.query(models.Delivery).one().attempts == 1
    post.side_effect = None
    push(client, mid, 200)
    notify.dispatch()
    assert "Closed" in post.call_args.kwargs["json"]["text"]
    assert len(client.get(base + "/events").json()) == 2
    assert notify.quiet(notify.Destination(kind="email", quiet_start=22, quiet_end=5), 1)


@pytest.mark.parametrize("kind", ["slack", "discord", "telegram", "email", "webhook"])
def test_transport(monkeypatch, kind):
    post = Mock()
    smtp = MagicMock()
    monkeypatch.setattr(httpx, "post", post)
    monkeypatch.setattr(notify.smtplib, "SMTP_SSL", smtp)
    notify.send(
        notify.Destination(kind=kind, url=url, username="u", sender="a@example.org", recipient="b@example.org"), "hello"
    )
    if kind == "email":
        smtp.return_value.__enter__.return_value.send_message.assert_called_once()
    else:
        post.assert_called_once()


def test_report(client, monkeypatch):
    mid = add(client, "=SUM(1)")
    add(client, "hidden")
    for _ in range(5):
        push(client, mid, 200)
    push(client, mid, 503, 3000)
    for days in [1, 7, 30, 90]:
        result = client.get(f"{base}/dashboard?days={days}").json()["services"][0]
        assert result["uptime"] == 83.333 and result["anomaly"] and len(result["series"]) == 6
    assert "'=SUM" in client.get(base + "/report.csv").text
    assert client.get(base + "/report").status_code == 200
    assert client.get("/public/status").status_code == 404
    monkeypatch.setattr(settings, "public_ids", [mid])
    path = f"{base}/monitors/{mid}/maintenance"
    assert client.post(path, json=dict(start=1, end=2, note="x")).status_code == 422
    client.post(path, json=dict(start=time.time() - 5, end=time.time() + 60, note="Upgrade"))
    push(client, mid)
    res = client.get("/public/status")
    assert "hidden" not in res.text and url not in res.text
    assert res.json()["services"][0]["state"] == "Maintenance"
    assert client.delete(f"{base}/monitors/{mid}").status_code == 409
    monkeypatch.setattr(settings, "public_ids", [])
    assert client.delete(f"{base}/monitors/{mid}").status_code == 204


def test_assistant(client, monkeypatch):
    assert client.post(base + "/ai", json={}).status_code == 503
    monkeypatch.setattr(settings, "ai_url", url)
    monkeypatch.setattr(httpx, "post", Mock(side_effect=httpx.ConnectError("offline")))
    assert client.post(base + "/ai", json={}).status_code == 502
    response = httpx.Response(
        200, request=httpx.Request("POST", url), json={"choices": [{"message": {"content": "OK"}}]}
    )
    monkeypatch.setattr(httpx, "post", Mock(return_value=response))
    assert client.post(base + "/ai", json={}).json() == {"answer": "OK"}


def test_parallel(client, monkeypatch):
    add(client)
    target = worker.due({url})[0]
    monkeypatch.setattr(worker, "probe", lambda _: worker.MetricIn(status_code=200, latency_ms=1))
    with ThreadPoolExecutor(5) as pool:
        assert sum(pool.map(lambda _: worker.perform(target, None), range(5))) == 1
    assert not worker.due({url})


def test_heartbeat(client, monkeypatch, tmp_path):
    add(client)
    config = tmp_path / "config.json"
    config.write_text(json.dumps({url: {"kind": "heartbeat"}}))
    monkeypatch.setattr(sys, "argv", ["worker", "--policy", str(config), "--once"])
    worker.main()
    with SessionLocal() as db:
        assert db.query(models.Metric).count() == 0
        db.query(models.Monitor).one().created_at -= timedelta(minutes=5)
        db.query(models.Lease).delete()
        db.commit()
    worker.main()
    with SessionLocal() as db:
        sample = db.query(models.Metric).one()
        assert sample.status_code == 0
        sample.recorded_at -= timedelta(days=200)
        db.commit()
    worker.cleanup()
    assert client.get(base + "/overview").json()[0]["state"] == "Waiting"


def test_probes(monkeypatch):
    monkeypatch.setattr(probes.dns.resolver, "resolve", lambda *a, **kw: True)
    monkeypatch.setattr(probes.socket, "create_connection", MagicMock())
    context = MagicMock()
    context.wrap_socket.return_value.__enter__.return_value.getpeercert.return_value = {
        "notAfter": "Jan  1 00:00:00 2099 GMT"
    }
    monkeypatch.setattr(probes.ssl, "create_default_context", lambda **kw: context)
    response = Mock()
    response.raise_for_status.return_value.json.return_value = {
        "events": [{"eventAction": "expiration", "eventDate": "2099-01-01T00:00:00Z"}]
    }
    monkeypatch.setattr(httpx, "get", lambda *a, **kw: response)
    for kind in ["dns", "tls", "tcp", "domain"]:
        assert probes.check(url, probes.Policy(kind=kind)) == 200
    stream = MagicMock()
    stream.__enter__.return_value.status_code = 200
    stream.__enter__.return_value.iter_raw.return_value = [b"ready"]
    monkeypatch.setattr(httpx.Client, "stream", lambda *a, **kw: stream)
    assert probes.check(url, probes.Policy(method="POST", body="x", keyword="ready")) == 200
    assert probes.check(url, probes.Policy(keyword="missing")) == 503
    assert probes.check(url, probes.Policy(expected=201)) == 503
    check = Mock(side_effect=[0, 503, 204])
    monkeypatch.setattr(probes, "check", check)
    assert probes.run(url, probes.Policy(retries=2)).status_code == 204


def test_escalation_and_suppression(client, encrypted, monkeypatch):
    mid = add(client)
    notify.configure(json.dumps([{"kind": "webhook", "url": url, "escalate_minutes": 5}]))
    post = Mock()
    monkeypatch.setattr(httpx, "post", post)
    push(client, mid)
    notify.dispatch()
    post.assert_not_called()
    with SessionLocal() as db:
        item = db.query(models.Delivery).one()
        assert item.body.startswith("Reminder") and item.due > time.time() + 200
        item.due = 0
        db.commit()
    notify.dispatch()
    post.assert_called_once()
    push(client, mid, 200)
    notify.dispatch()
    post.assert_called_once()
    client.post(
        f"{base}/monitors/{mid}/maintenance", json={"start": time.time() - 10, "end": time.time() + 30, "note": "plan"}
    )
    probe = Mock()
    monkeypatch.setattr(worker, "probe", probe)
    assert worker.perform(worker.due({url})[0], None) == 0
    probe.assert_not_called()


def test_report_csv_quoting(client):
    name = 'Store, "EU"'
    mid = add(client, name)
    push(client, mid, 200, 42)
    res = client.get(base + "/report.csv")
    assert res.status_code == 200
    rows = list(csv.DictReader(io.StringIO(res.text)))
    assert len(rows) == 1
    row = rows[0]
    assert row["id"] == str(mid)
    assert row["name"] == name
    assert row["state"] == "Up"
    assert row["anomaly"] == "False"
    assert row["samples"] == "1"
    assert row["uptime"] == "100.0"
    assert row["latency"] == "42.0"


def test_worker_loop(client, monkeypatch):
    add(client)
    monkeypatch.setattr(sys, "argv", ["worker", "--allow", url])
    monkeypatch.setattr(worker, "probe", lambda _: worker.MetricIn(status_code=204, latency_ms=1))
    sleeper = Mock(side_effect=[None, KeyboardInterrupt])
    monkeypatch.setattr(worker.time, "sleep", sleeper)
    with pytest.raises(KeyboardInterrupt):
        worker.main()
    assert client.get(base + "/overview").json()[0]["state"] == "Up"
