# Contributing to PulseWatch

Follow the README setup, then run these checks from the repository root.

```sh
ruff check .
python -m pytest -q --cov=app --cov-fail-under=90
python -m mypy app --check-untyped-defs
docker compose config -q
```

Tests use a temporary SQLite database. Keep examples synthetic and remove
API keys and private URLs from reports. For bugs, include the Python version,
database type, smallest reproducer and expected versus observed behavior.

Open a focused pull request with a regression test. Include a screenshot for
dashboard changes and document any new environment settings. Good starting
points include accessibility improvements and additional notification provider tests.
