"""Run one worker per database. Only operator-supplied URLs are requested."""

import argparse
import logging
import time

import httpx
from pydantic import HttpUrl
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.database import Base, SessionLocal, engine
from app.models import Monitor
from app.routers.monitors import ingest_metric
from app.schemas import MetricIn

log = logging.getLogger("pulsewatch.worker")


def approved_url(value: str) -> str:
    url = HttpUrl(value)
    if url.username or url.password or url.fragment is not None:
        raise ValueError("Use an HTTP(S) URL without credentials or fragments")
    return str(url)


def probe(url: str) -> MetricIn:
    start = time.monotonic()
    try:
        with (
            httpx.Client(timeout=5, follow_redirects=False, trust_env=False) as client,
            client.stream("GET", url) as response,
        ):
            status = response.status_code
    except (httpx.HTTPError, httpx.InvalidURL):
        status = 0
    return MetricIn(status_code=status, latency_ms=(time.monotonic() - start) * 1000)


def tick(approved: set[str], last: dict) -> int:
    with SessionLocal() as db:
        monitors = db.scalars(select(Monitor).where(Monitor.enabled.is_(True))).all()
    active = {(m.id, m.created_at, m.target_url) for m in monitors if m.target_url in approved}
    for key in last.keys() - active:
        del last[key]
    count = 0
    for m in monitors:
        key = (m.id, m.created_at, m.target_url)
        if key not in active:
            continue
        now = time.monotonic()
        if key in last and now - last[key] < m.interval_seconds:
            continue
        sample = probe(m.target_url)
        with SessionLocal() as db:
            current = db.get(Monitor, m.id, with_for_update=True)
            if not current or not current.enabled or (current.id, current.created_at, current.target_url) != key:
                continue
            ingest_metric(m.id, sample, db)
            last[key] = now
            count += 1
            log.info("Monitor %d returned %d in %.0f ms", m.id, sample.status_code, sample.latency_ms)
    return count


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow", type=approved_url, action="append", required=True)
    parser.add_argument("--once", action="store_true", help="Check matching monitors once and exit")
    args = parser.parse_args()
    logging.basicConfig(level=logging.INFO)
    Base.metadata.create_all(engine)
    approved = set(args.allow)
    last = {}
    while True:
        try:
            count = tick(approved, last)
            if args.once:
                if not count:
                    raise SystemExit("No enabled monitors matched the approved URLs")
                return
        except SQLAlchemyError:
            if args.once:
                raise
            log.error("Database error. Retrying in five seconds.")
            time.sleep(5)
        time.sleep(1)


if __name__ == "__main__":
    main()
