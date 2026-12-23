"""Run only explicitly approved checks."""

import argparse
import logging
import secrets
import time
from concurrent.futures import Future, ThreadPoolExecutor
from datetime import timedelta, timezone
from pathlib import Path
from typing import cast

from pydantic import HttpUrl, TypeAdapter
from sqlalchemy import delete, select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.exc import IntegrityError, SQLAlchemyError

from app.config import settings
from app.database import Base, SessionLocal, engine
from app.models import Event, Lease, Maintenance, Metric, Monitor, utcnow
from app.notify import dispatch
from app.probes import Policy, run
from app.routers.monitors import ingest_metric
from app.schemas import MetricIn


def approved_url(value: str) -> str:
    url = HttpUrl(value)
    if url.username or url.password or url.fragment is not None:
        raise ValueError("Use an HTTP(S) URL without credentials or fragments")
    return str(url)


def probe(url: str) -> MetricIn:
    return run(url, Policy())


def claim(key: str, seconds: int) -> str | None:
    token = secrets.token_hex(16)
    now = time.time()
    with SessionLocal() as db:
        changed = db.execute(
            update(Lease).where(Lease.key == key, Lease.until <= now).values(until=now + seconds, token=token)
        )
        if not cast(CursorResult, changed).rowcount:
            db.add(Lease(key=key, until=now + seconds, token=token))
        try:
            db.commit()
        except IntegrityError:
            return None
    return token


def perform(m, policy):
    key = f"monitor:{m.id}"
    with SessionLocal() as db:
        current_time = time.time()
        if db.scalar(
            select(Maintenance.id).where(
                Maintenance.monitor_id == m.id, Maintenance.start <= current_time, Maintenance.end > current_time
            )
        ):
            return 0
    token = claim(key, 120)
    if not token:
        return 0
    if policy and policy.kind == "heartbeat":
        sample = MetricIn(status_code=0, latency_ms=0)
    else:
        sample = run(m.target_url, policy) if policy else probe(m.target_url)
    with SessionLocal() as db:
        owned = db.execute(
            update(Lease).where(Lease.key == key, Lease.token == token).values(until=time.time() + m.interval_seconds)
        )
        if not cast(CursorResult, owned).rowcount:
            return 0
        current = db.get(Monitor, m.id, with_for_update=True)
        now = time.time()
        if (
            not current
            or not current.enabled
            or current.created_at != m.created_at
            or current.target_url != m.target_url
            or db.scalar(
                select(Maintenance.id).where(
                    Maintenance.monitor_id == m.id, Maintenance.start <= now, Maintenance.end > now
                )
            )
        ):
            db.commit()
            return 0
        if policy and policy.kind == "heartbeat":
            last = (
                db.scalar(
                    select(Metric.recorded_at)
                    .where(Metric.monitor_id == m.id, Metric.up.is_(True))
                    .order_by(Metric.id.desc())
                    .limit(1)
                )
                or m.created_at
            )
            if (utcnow() - last.replace(tzinfo=timezone.utc)).total_seconds() < m.interval_seconds * 2:
                db.commit()
                return 0
        ingest_metric(m.id, sample, db)
        return 1


def due(approved):
    with SessionLocal() as db:
        return list(
            db.scalars(
                select(Monitor)
                .outerjoin(Lease, Lease.key == "monitor:" + Monitor.id.cast(Lease.key.type))
                .where(
                    Monitor.enabled.is_(True),
                    Monitor.target_url.in_(approved),
                    (Lease.until.is_(None)) | (Lease.until <= time.time()),
                )
            )
        )


def cleanup():
    cutoff = utcnow() - timedelta(days=settings.retention_days)
    with SessionLocal() as db:
        db.execute(delete(Metric).where(Metric.recorded_at < cutoff))
        db.execute(delete(Event).where(Event.created_at < cutoff))
        db.commit()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow", type=approved_url, action="append", default=[])
    parser.add_argument("--policy", type=Path)
    parser.add_argument("--once", action="store_true")
    args = parser.parse_args()
    policies = {}
    if args.policy:
        try:
            source = TypeAdapter(dict[str, Policy]).validate_json(args.policy.read_bytes())
            policies = {approved_url(k): v for k, v in source.items()}
        except ValueError:
            parser.error("Invalid policy file")
    approved = set(args.allow) | set(policies)
    Base.metadata.create_all(engine)
    jobs: dict[int, Future[int]] = {}
    with ThreadPoolExecutor(settings.concurrency) as pool, ThreadPoolExecutor(1) as sender:
        delivery = None
        while True:
            try:
                if claim("cleanup", 86400):
                    cleanup()
                if args.once:
                    list(pool.map(lambda m: perform(m, policies.get(m.target_url)), due(approved)))
                    dispatch()
                    return
                if delivery is None or delivery.done():
                    if delivery:
                        delivery.result()
                    delivery = sender.submit(dispatch)
                for ident, future in list(jobs.items()):
                    if future.done():
                        del jobs[ident]
                        future.result()
                for m in due(approved):
                    if len(jobs) >= settings.concurrency:
                        break
                    if m.id not in jobs:
                        jobs[m.id] = pool.submit(perform, m, policies.get(m.target_url))
            except SQLAlchemyError:
                if args.once:
                    raise
                delivery = None
                logging.error("Database operation failed")
                time.sleep(5)
            time.sleep(1)


if __name__ == "__main__":
    main()
