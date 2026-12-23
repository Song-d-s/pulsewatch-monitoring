# PulseWatch

Track HTTP results from your existing checks in one self-hosted dashboard.
PulseWatch records samples, groups repeated failures into incidents and
automatically closes them when a healthy result arrives.

**Bring your own probe.** PulseWatch does not visit stored URLs or schedule checks.
The dashboard shows the last report, even if a probe has stopped. Check the UTC
timestamp before interpreting a green result.

## Run locally

Use Python 3.12 or 3.13. From the repository root, create a virtual environment
with `python -m venv .venv`. Activate it with `.venv\Scripts\Activate.ps1`
in PowerShell or `source .venv/bin/activate` on macOS and Linux.

```sh
python -m pip install -r requirements.txt
python -m uvicorn app.main:app
```

Open the [dashboard](http://127.0.0.1:8000/) or [interactive API](http://127.0.0.1:8000/docs).
In a second activated terminal run `python demo.py` against a disposable local instance.
Each run adds three monitors with synthetic data. Checkout recovers after two
failures, Catalog is slow and Search is down. Refresh the dashboard and inspect
`GET /api/v1/alerts?resolved=true` for the closed Checkout incident.
Remove demo monitors by their printed IDs through the API docs.

### Docker Compose

Run `docker compose up --build` for the API and PostgreSQL on localhost.
Use `docker compose down` to stop them. The database persists in a named volume.

## Connect a sender

Create a monitor once and submit each result using its returned ID.

```python
import httpx

with httpx.Client(base_url="http://127.0.0.1:8000/api/v1/") as api:
    monitor = api.post("monitors", json={"name": "Store", "target_url": "https://example.com"})
    mid = monitor.raise_for_status().json()["id"]
    api.post(f"monitors/{mid}/metrics", json={"status_code": 200, "latency_ms": 82}).raise_for_status()
```

| Route | Purpose |
| --- | --- |
| GET /api/v1/overview | Latest result and state per monitor |
| GET, POST /api/v1/monitors | List or create monitors |
| GET, PATCH, DELETE /api/v1/monitors/{id} | Manage a monitor and its history |
| GET, POST /api/v1/monitors/{id}/metrics | Query or submit samples |
| GET /api/v1/alerts?resolved=false | List open incidents |
| GET /health, /ready, /metrics | Liveness, database readiness and Prometheus gauges |

HTTP 500–599 opens a critical incident. Other responses, including 4xx,
count as reachable. Latency above 1000 ms on reachable services opens a warning.
A severity change closes the previous incident. Repeated reports of the same
severity update its message. Disabled and interval settings are metadata for
senders. Stop submitting samples when disabling a monitor.

## Configuration

The local default is SQLite in `pulsewatch.db`. Set `PULSEWATCH_DATABASE_URL`
to override it or `PULSEWATCH_ALERT_LATENCY_MS` to change the warning threshold.
Set a nonempty `PULSEWATCH_API_KEY` to require the X-API-Key header on /api/v1.
The demo reads this key from the shell environment. The dashboard accepts it
in memory. Empty or missing keys leave the API open. Keep the service local
unless access is restricted behind TLS and authentication. Health checks,
aggregate metrics and API documentation remain public. Replace the development
POSTGRES_PASSWORD before deploying Compose with real data.

See [Contributing](CONTRIBUTING.md) and the [MIT license](LICENSE).
