import time
from datetime import timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Response
from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app import models, schemas
from app.config import settings
from app.database import get_db
from app.notify import transition
from app.security import require_api_key

router = APIRouter(prefix="/api/v1", dependencies=[Depends(require_api_key)])


def _get_monitor(db: Session, monitor_id: int) -> models.Monitor:
    monitor = db.get(models.Monitor, monitor_id)
    if monitor is None:
        raise HTTPException(status_code=404, detail="Monitor not found")
    return monitor


@router.post("/monitors", response_model=schemas.MonitorOut, status_code=201)
def create_monitor(payload: schemas.MonitorCreate, db: Session = Depends(get_db)):
    if db.scalar(select(models.Monitor).where(models.Monitor.name == payload.name)):
        raise HTTPException(status_code=409, detail="Monitor name already exists")
    data = payload.model_dump()
    data["target_url"] = str(payload.target_url)
    monitor = models.Monitor(**data)
    db.add(monitor)
    db.commit()
    db.refresh(monitor)
    return monitor


@router.get("/monitors", response_model=list[schemas.MonitorOut])
def list_monitors(db: Session = Depends(get_db)):
    return db.scalars(select(models.Monitor).order_by(models.Monitor.id)).all()


@router.get("/monitors/{monitor_id}", response_model=schemas.MonitorOut)
def get_monitor(monitor_id: int, db: Session = Depends(get_db)):
    return _get_monitor(db, monitor_id)


@router.patch("/monitors/{monitor_id}", response_model=schemas.MonitorOut)
def update_monitor(monitor_id: int, payload: schemas.MonitorUpdate, db: Session = Depends(get_db)):
    monitor = _get_monitor(db, monitor_id)
    for field, value in payload.model_dump(exclude_unset=True, exclude_none=True).items():
        setattr(monitor, field, str(value) if field == "target_url" else value)
    db.commit()
    db.refresh(monitor)
    return monitor


@router.delete("/monitors/{monitor_id}", status_code=204)
def delete_monitor(monitor_id: int, db: Session = Depends(get_db)):
    from sqlalchemy import delete

    monitor = _get_monitor(db, monitor_id)
    if monitor_id in settings.public_ids:
        raise HTTPException(409, "Remove the public status ID before deleting this monitor")
    for model in (models.Event, models.Maintenance, models.Delivery):
        db.execute(delete(model).where(model.monitor_id == monitor_id))
    db.execute(delete(models.Lease).where(models.Lease.key == f"monitor:{monitor_id}"))
    db.delete(monitor)
    db.commit()
    return Response(status_code=204)


@router.post("/monitors/{monitor_id}/metrics", response_model=schemas.MetricOut, status_code=201)
def ingest_metric(monitor_id: int, payload: schemas.MetricIn, db: Session = Depends(get_db)):
    monitor = _get_monitor(db, monitor_id)
    up = 100 <= payload.status_code < 500
    metric = models.Metric(monitor_id=monitor.id, latency_ms=payload.latency_ms, status_code=payload.status_code, up=up)
    db.add(metric)
    # Serialize incident transitions per monitor, including on SQLite.
    db.execute(update(models.Monitor).where(models.Monitor.id == monitor_id).values(enabled=models.Monitor.enabled))
    severity = None
    if not up:
        severity = "critical"
        reason = f"HTTP {payload.status_code}" if payload.status_code else "connection failed"
        message = f"{monitor.name} down: {reason}"
    elif payload.latency_ms > settings.alert_latency_ms:
        severity = "warning"
        message = f"{monitor.name} slow: {payload.latency_ms:.0f} ms"

    now = time.time()
    paused = db.scalar(
        select(models.Maintenance.id).where(
            models.Maintenance.monitor_id == monitor_id, models.Maintenance.start <= now, models.Maintenance.end > now
        )
    )
    if paused or not monitor.enabled:
        db.commit()
        return metric
    if severity and settings.confirmations > 1:
        prior = list(
            db.scalars(
                select(models.Metric)
                .where(models.Metric.monitor_id == monitor_id)
                .order_by(models.Metric.id.desc())
                .limit(settings.confirmations - 1)
            )
        )
        if len(prior) < settings.confirmations - 1 or any(
            ("critical" if not item.up else "warning" if item.latency_ms > settings.alert_latency_ms else None)
            != severity
            for item in prior
        ):
            db.commit()
            return metric
    active = db.scalars(
        select(models.Alert)
        .where(models.Alert.monitor_id == monitor_id, models.Alert.resolved.is_(False))
        .order_by(models.Alert.id)
    ).all()
    for alert in active:
        if alert.severity == severity:
            alert.message = message
            severity = None
        else:
            alert.resolved = True
            transition(db, monitor, "closed", alert.severity)
    if severity:
        transition(db, monitor, "opened", severity)
        db.add(models.Alert(monitor_id=monitor_id, severity=severity, message=message))
    db.commit()
    db.refresh(metric)
    return metric


@router.get("/monitors/{monitor_id}/metrics", response_model=list[schemas.MetricOut])
def list_metrics(monitor_id: int, limit: int = 100, db: Session = Depends(get_db)):
    _get_monitor(db, monitor_id)
    limit = max(1, min(limit, 1000))
    stmt = (
        select(models.Metric)
        .where(models.Metric.monitor_id == monitor_id)
        .order_by(models.Metric.recorded_at.desc(), models.Metric.id.desc())
        .limit(limit)
    )
    return db.scalars(stmt).all()


@router.get("/alerts", response_model=list[schemas.AlertOut])
def list_alerts(resolved: bool | None = None, db: Session = Depends(get_db)):
    stmt = select(models.Alert).order_by(models.Alert.id.desc())
    if resolved is not None:
        stmt = stmt.where(models.Alert.resolved == resolved)
    return db.scalars(stmt).all()


@router.get("/overview")
def overview(db: Session = Depends(get_db)):
    latest_id = (
        select(models.Metric.id)
        .where(models.Metric.monitor_id == models.Monitor.id)
        .order_by(models.Metric.id.desc())
        .limit(1)
        .correlate(models.Monitor)
        .scalar_subquery()
    )
    rows = db.execute(
        select(models.Monitor, models.Metric)
        .outerjoin(models.Metric, models.Metric.id == latest_id)
        .order_by(models.Monitor.name)
    )
    now = time.time()
    paused = set(
        db.scalars(
            select(models.Maintenance.monitor_id).where(models.Maintenance.start <= now, models.Maintenance.end > now)
        )
    )
    result = []
    for monitor, sample in rows:
        state = "Waiting"
        if monitor.id in paused:
            state = "Maintenance"
        elif not monitor.enabled:
            state = "Disabled"
        elif sample:
            state = "Up" if sample.up else "Down"
            if sample.up and sample.latency_ms > settings.alert_latency_ms:
                state = "Slow"
            recorded = sample.recorded_at
            if recorded.tzinfo is None:
                recorded = recorded.replace(tzinfo=timezone.utc)
            if models.utcnow() - recorded > timedelta(seconds=2 * monitor.interval_seconds):
                state = "Stale"
        result.append(
            {
                "id": monitor.id,
                "name": monitor.name,
                "state": state,
                "latest": schemas.MetricOut.model_validate(sample) if sample else None,
            }
        )
    return result
