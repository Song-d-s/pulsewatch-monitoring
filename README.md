# PulseWatch

Track HTTP results from your existing checks in one self-hosted dashboard.
PulseWatch records samples, groups repeated failures into incidents and
automatically closes them when a healthy result arrives.

Use the built-in worker for scheduled GET requests or push samples from
existing probes. The dashboard marks a monitor **Stale** when its latest
sample is more than two monitoring intervals old.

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

## Schedule your first check

With the API running, create a monitor in the interactive docs using
`POST /api/v1/monitors` and this JSON body.

```json
{"name":"Local API","target_url":"http://127.0.0.1:8000/health","interval_seconds":30}
```

In another activated terminal in the same directory, run one worker against
the same SQLite file or PostgreSQL database as the server.

```sh
python -m app.worker --allow http://127.0.0.1:8000/health
```

For Compose, run this command instead in a second terminal.

```sh
docker compose exec api python -m app.worker --allow http://127.0.0.1:8000/health
```

Refresh the dashboard to see HTTP 200. Add `--once` for one pass or press
Ctrl+C to stop. Repeat `--allow` for each exact, trusted URL you operate.
The worker starts immediately, then checks enabled matching monitors at their
configured intervals. It runs sequentially with five-second network operation
timeouts, so slow endpoints can delay the next check. Run a single worker per
database. Restarting resets its schedule. It never follows redirects or sends
your API key. Avoid secrets in URLs. It measures time to response headers.
A connection failure records status 0 and opens a critical incident.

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
severity update its message. External senders must honor the enabled flag and interval themselves.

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
