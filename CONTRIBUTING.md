# Contributing to PulseWatch

## Your first pull request

1. Explore the [interactive demo](https://naninetha05.github.io/pulsewatch-monitoring/) or read the [roadmap](ROADMAP.md).
2. Browse [good first issues](https://github.com/naninetha05/pulsewatch-monitoring/labels/good%20first%20issue). Check for existing work and comment with your approach.
3. Fork the repository and clone your fork. Create a branch with `git switch -c improve-heartbeat-example` or a name that describes your change.
4. Make one focused change. Include a reproducer or before-and-after screenshots where useful. Keep credentials and local configuration out of commits.
5. Push your branch to your fork and open a pull request against main. Link the issue and describe what you tested.

For a demo-only change, run `python -m http.server 8080 --bind 127.0.0.1 --directory docs`
and visit http://127.0.0.1:8080. Test outage, recovery, status view and reset on a narrow screen.
No database or secrets are needed. For documentation changes, preview Markdown and check links.

## Application changes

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
