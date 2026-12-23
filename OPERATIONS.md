# Operating PulseWatch 2

## Upgrade from 1.0

Stop all workers and the API. Back up the database and existing .env. Test
the backup on a separate instance. Install the new requirements. Set a long,
random PULSEWATCH_API_KEY, generate PULSEWATCH_ENCRYPTION_KEY with
`python -c "from cryptography.fernet import Fernet;print(Fernet.generate_key().decode())"`
and keep it private. Set PULSEWATCH_DATABASE_URL to the existing database.
Run `python -m alembic upgrade head` once before restarting any processes.
The migration adds tables and preserves v1 rows. With Compose, build the new
image and use `docker compose run --rm api python -m alembic upgrade head`
against the original volume. Avoid resetting POSTGRES_PASSWORD on an existing
volume without also updating PostgreSQL. Restore backups and v1 code to roll back.

Use a TLS reverse proxy, restricted network access and private secret storage.
The worker and API need matching database and encryption settings. Keep clocks
synchronized. Loss of the encryption key prevents TOTP and channel decryption.

## Accounts

All /api/v1 routes require X-API-Key. Without configured credentials they reject requests.
The bootstrap key is an admin. POST /api/v1/admin/users with
`{"name":"ops","role":"admin","totp":true}` returns a key and optional TOTP
seed once. Enroll the seed in an authenticator and test access before removing
the bootstrap key from the environment. Each OTP is valid for one request
in its 30-second slot via X-OTP. Refresh manually for these accounts.
Use a separate account for automated clients. List accounts with GET on
the same route and revoke with DELETE /api/v1/admin/users/{id}. Rotate
by creating a replacement before revocation. The server stores key digests.

Viewers can read private reporting and monitors, including URLs. Editors
can also submit results and manage monitors and windows. Admins manage users,
inspect the last 500 authorized write attempts at /api/v1/admin/audit and
use the optional assistant. PULSEWATCH_RATE_LIMIT defaults to 120 protected
requests per minute per client IP per process. Use a gateway for global quotas.
The dashboard shell, docs, /health, /ready and aggregate /metrics are public.

## Worker policies

Only approve destinations you operate. Never store credentials in URLs.
The local policy file maps exact normalized monitor URLs to operator-controlled
checks. Use `python -m app.worker --policy policy.json`. Keep that file private.

```json
{
  "https://example.org/health":{"kind":"http","keyword":"ready","expected":200,"timeout":5,"retries":1},
  "https://example.org/query":{"method":"POST","headers":{"Content-Type":"application/json"},"body":"{}"},
  "https://example.org:8443/":{"kind":"tcp"},
  "https://example.org/dns":{"kind":"dns"},
  "https://example.org/cert":{"kind":"tls","days":21},
  "https://rdap.verisign.com/com/v1/domain/example.com":{"kind":"domain","days":30},
  "https://example.org/nightly":{"kind":"heartbeat"}
}
```

TCP and TLS use the host and port. DNS resolves an A record. TLS validates
the chain and checks expiry. Domain checks require a registry RDAP endpoint
with an expiration event. A heartbeat expects successful external samples
at /api/v1/monitors/{id}/metrics, for example
`{"status_code":200,"latency_ms":10}`. After two intervals without success
the worker emits failures. HTTP keyword matching scans up to 1 MiB of raw
identity content. Use POST only for safe repeatable operations. Each attempt
has an operation timeout, not an overall deadline. Do not configure multiple
monitors for the same URL if POST calls have side effects.

Workers use PULSEWATCH_CONCURRENCY threads (default 8) and database claims.
Checks have 120-second leases. A stalled probe may be retried elsewhere after
expiry. A superseded worker cannot commit its result. Use PostgreSQL for
multiple workers, and identical policies. Scheduling resumes after completion.
PULSEWATCH_RETENTION_DAYS defaults to 100 for samples and timeline events,
pruned daily by workers. Account audits and alert rows are separate.

## Incidents and notification channels

PULSEWATCH_CONFIRMATIONS defaults to 2 consecutive samples at the same
severity. Set it to 1 for v1 behavior. PULSEWATCH_ALERT_LATENCY_MS defaults
to 1000. Recovery takes one healthy sample. Run a worker even for external
senders to deliver notifications. No providers are configured initially.

Save only the destinations you need in a protected channels.json.

```json
[
 {"kind":"webhook","url":"https://example.org/hook","quiet_start":22,"quiet_end":6,"repeat_minutes":30},
 {"kind":"slack","url":"https://hooks.slack.com/services/REPLACE"},
 {"kind":"discord","url":"https://discord.com/api/webhooks/REPLACE"},
 {"kind":"telegram","token":"REPLACE","chat_id":"REPLACE"},
 {"kind":"email","host":"smtp.example.org","port":465,"username":"ops","password":"REPLACE","sender":"ops@example.org","recipient":"oncall@example.org","escalate_minutes":15}
]
```

Use `Get-Content channels.json -Raw | python -m app.notify` in PowerShell
or `python -m app.notify < channels.json` in a POSIX shell after migration.
This local command replaces all destinations and pending deliveries.
The database stores encrypted settings. Secure or remove the plaintext file.
Email uses SMTP over TLS. Webhooks receive a JSON text field. Quiet hours are
integer UTC hours with exclusive end. Equal hours disable quiet time.
An escalation channel receives reminders only after a delay. Recovery cancels
queued reminders and undelivered opening notices. Delivery failures retry
with backoff up to one hour. Duplicates are possible during transport failures.

## Reporting and sharing

Use /api/v1/report?days=7 for a weekly summary or /api/v1/report.csv?days=7
for a download. GET /api/v1/events returns the latest 200 transitions.
POST /api/v1/monitors/{id}/maintenance accepts start and end as UTC Unix
seconds plus a note. HTTP senders should pause too, since externally submitted
samples still count toward reported uptime. Set PULSEWATCH_PUBLIC_IDS to a
JSON list such as [1,3] and PULSEWATCH_BRAND to your organization name.
Share /status through your own HTTPS domain. Public names, maintenance notes
and incident history must contain no secrets. Remove IDs before deleting monitors.

The optional admin assistant sends a question, service names, weekly aggregates
and up to 50 incident events to a configured chat completions endpoint.
Set PULSEWATCH_AI_URL to its complete trusted HTTPS endpoint, PULSEWATCH_AI_MODEL
and optionally PULSEWATCH_AI_TOKEN. POST /api/v1/ai accepts a question field.
Review suggestions independently. No external AI calls occur by default.

## Kubernetes

Provision PostgreSQL first. Migrate it once from a trusted environment.
Create a Kubernetes Secret named pulsewatch with PULSEWATCH_DATABASE_URL
(using postgresql+psycopg), PULSEWATCH_API_KEY and PULSEWATCH_ENCRYPTION_KEY.
Configure registry credentials if required. From the repository root run
`helm upgrade --install pulsewatch charts/pulsewatch --set 'approved[0]=https://example.org/health'`
using your own approved URL. The ClusterIP service exposes port 8000.
The chart deploys separate API and worker pods. Configure ingress, TLS,
resource limits and backups to suit your cluster.
