![PulseWatch — Self-hosted service monitoring](docs/banner.svg)

# PulseWatch

[![Stars](https://img.shields.io/github/stars/naninetha05/pulsewatch-monitoring?style=flat-square)](https://github.com/naninetha05/pulsewatch-monitoring/stargazers) [![Forks](https://img.shields.io/github/forks/naninetha05/pulsewatch-monitoring?style=flat-square)](https://github.com/naninetha05/pulsewatch-monitoring/forks) [![Stable release](https://img.shields.io/github/v/release/naninetha05/pulsewatch-monitoring?style=flat-square)](https://github.com/naninetha05/pulsewatch-monitoring/releases/latest) [![Contributors](https://img.shields.io/github/contributors/naninetha05/pulsewatch-monitoring?style=flat-square)](https://github.com/naninetha05/pulsewatch-monitoring/graphs/contributors) [![Coverage gate](https://img.shields.io/badge/CI_coverage_gate-90%25-086555?style=flat-square)](https://github.com/naninetha05/pulsewatch-monitoring/actions/workflows/ci.yml)

[Project tour](https://naninetha05.github.io/pulsewatch-monitoring/start/) · [Watch the 30-second walkthrough](https://naninetha05.github.io/pulsewatch-monitoring/pulsewatch.mp4)

**[Try the live demo](https://naninetha05.github.io/pulsewatch-monitoring/)** · [Public status preview](https://naninetha05.github.io/pulsewatch-monitoring/#status) · [First issues](https://github.com/naninetha05/pulsewatch-monitoring/labels/good%20first%20issue) · [Discussions](https://github.com/naninetha05/pulsewatch-monitoring/discussions) · [Roadmap](ROADMAP.md)

Choose a service, simulate an outage and restore it. The interactive preview runs
entirely in your browser with synthetic data and resets when you reload.
It never probes real websites or sends notifications.

Self-hosted service monitoring with a FastAPI dashboard, concurrent probes,
incident notifications and an optional public status page. Run it with SQLite
on one machine or share PostgreSQL across workers.

[CI](https://github.com/naninetha05/pulsewatch-monitoring/actions/workflows/ci.yml) ·
[Releases](https://github.com/naninetha05/pulsewatch-monitoring/releases) ·
[Operations guide](OPERATIONS.md) · [Changelog](CHANGELOG.md) · [Security](SECURITY.md)

[![Simulate an outage and restore Checkout API in the browser demo](docs/recovery.gif)](https://naninetha05.github.io/pulsewatch-monitoring/)

[Full dashboard screenshot](docs/dashboard.png) · [Sample public status page](https://naninetha05.github.io/pulsewatch-monitoring/#status)

## Start locally

Use Python 3.12 or 3.13 in a virtual environment. From the repository root run
`python -m pip install -r requirements.txt`. Generate a private configuration
file once. The command refuses to overwrite an existing .env.

```sh
python -c "import secrets; from cryptography.fernet import Fernet; print('PULSEWATCH_API_KEY='+secrets.token_urlsafe(32),'PULSEWATCH_ENCRYPTION_KEY='+Fernet.generate_key().decode(),'POSTGRES_PASSWORD='+secrets.token_hex(24),sep=chr(10),file=open('.env','x'))"
python -m alembic upgrade head
python -m uvicorn app.main:app
```

Open the [dashboard](http://127.0.0.1:8000/) and enter the API key from your private
.env file. In a second terminal run `python demo.py` to populate synthetic
monitors in a disposable local instance. Use the same directory and environment.
The dashboard refreshes every 15 seconds for key-only accounts.

### Monitor the local API

In [interactive docs](http://127.0.0.1:8000/docs), use POST /api/v1/monitors
with the X-API-Key header and this JSON.

```json
{"name":"Local API","target_url":"http://127.0.0.1:8000/health","interval_seconds":30}
```

Start the worker from the same directory with
`python -m app.worker --allow http://127.0.0.1:8000/health`.
The first sample should arrive within a few seconds. Repeat --allow for other
approved endpoints. Use --once for one pass over due checks.

### Docker Compose and cloud

With the private .env above, run `docker compose up --build -d` for PostgreSQL and
the API. Use `docker compose exec api python -m app.worker --allow http://127.0.0.1:8000/health`
for the worker. The local Python and Compose defaults use different databases.

[Deploy the API to Render](https://render.com/deploy?repo=https://github.com/naninetha05/pulsewatch-monitoring)
using the included Blueprint. Review costs first. It requests a paid instance
and persistent disk. Retrieve the generated API key privately and supply a
Fernet encryption key. Use external senders with this API-only deployment.

The image reference is `ghcr.io/naninetha05/pulsewatch-monitoring:v2.0.0`.
Package visibility can require a GitHub login. See the [Helm instructions](OPERATIONS.md#kubernetes).

## What a result means

| Reading | Interpretation |
|---|---|
| 100–499 | Reachable, including redirects and 4xx, unless an expected status is configured |
| 500–599 | Failed check, including synthetic 503 for policy mismatches |
| 0 | Transport or probe failure |
| Over 1000 ms | Slow if otherwise reachable |
| Two missed intervals | Stale after a previous sample |
| Maintenance | Scheduled suppression of checks and incident transitions |

Uptime is the fraction of reported samples that were reachable, not a
time-weighted availability guarantee. Missing periods add no samples. The
last 1, 7, 30 and 90 days are selectable. The chart displays up to 60 recent
samples. A spike is flagged above three times average latency and 100 ms
with at least five samples. The service does not follow redirects.

## Architecture

![Approved targets feed worker checks and external senders submit API samples. Storage feeds reporting and notification delivery.](docs/architecture.svg)

## Choosing a monitoring tool

| Project | A workflow to try |
|---|---|
| [PulseWatch](OPERATIONS.md) | Combine a Python API, external heartbeat senders and operator-approved probes. |
| [Uptime Kuma](https://github.com/louislam/uptime-kuma#features) | Monitor ping and Docker containers, or host multiple status pages. |
| [Prometheus Blackbox Exporter](https://github.com/prometheus/blackbox_exporter) | Collect HTTP, ICMP or gRPC probe metrics for Prometheus. |

Read [Operations](OPERATIONS.md) for account roles, alert delivery, check policies,
migration, reporting and monitoring limits. See [Contributing](CONTRIBUTING.md)
and the [MIT license](LICENSE).

## Join the project

Pick a [beginner task](https://github.com/naninetha05/pulsewatch-monitoring/labels/good%20first%20issue)
or browse [help wanted](https://github.com/naninetha05/pulsewatch-monitoring/labels/help%20wanted).
Comment on an issue to coordinate, then follow the [contribution guide](CONTRIBUTING.md).
Questions belong in [Q&A](https://github.com/naninetha05/pulsewatch-monitoring/discussions/categories/q-a).
Share proposals in [Ideas](https://github.com/naninetha05/pulsewatch-monitoring/discussions/categories/ideas).

## Contributors

[![Contributors to PulseWatch](https://contrib.rocks/image?repo=naninetha05/pulsewatch-monitoring)](https://github.com/naninetha05/pulsewatch-monitoring/graphs/contributors)

Maintained by [@naninetha05](https://github.com/naninetha05).
[See everyone credited in the GitHub contributors graph](https://github.com/naninetha05/pulsewatch-monitoring/graphs/contributors).
Documentation, accessibility reviews, tests and reproducible bug reports are welcome.
