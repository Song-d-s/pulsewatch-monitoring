"""Configure channels locally with python -m app.notify < channels.json."""

import logging
import smtplib
import ssl
import sys
import time
from datetime import datetime, timezone
from email.message import EmailMessage
from typing import Literal, cast

import httpx
from pydantic import BaseModel, Field, TypeAdapter
from sqlalchemy import delete, select
from sqlalchemy.engine import CursorResult

from app.database import SessionLocal
from app.models import Channel, Delivery, Event
from app.security import cipher


class Destination(BaseModel):
    kind: Literal["webhook", "slack", "discord", "telegram", "email"]
    url: str = ""
    token: str = ""
    chat_id: str = ""
    host: str = ""
    port: int = 465
    sender: str = ""
    recipient: str = ""
    username: str = ""
    password: str = ""
    quiet_start: int = Field(default=0, ge=0, le=23)
    quiet_end: int = Field(default=0, ge=0, le=23)
    repeat_minutes: int = Field(default=0, ge=0)
    escalate_minutes: int = Field(default=0, ge=0)


def decode(channel):
    return Destination.model_validate_json(cipher().decrypt(channel.encrypted.encode()))


def configure(data):
    destinations = TypeAdapter(list[Destination]).validate_json(data)
    with SessionLocal() as db:
        db.execute(delete(Delivery))
        db.execute(delete(Channel))
        for item in destinations:
            encrypted = cipher().encrypt(item.model_dump_json().encode()).decode()
            db.add(Channel(encrypted=encrypted))
        db.commit()


def transition(db, monitor, kind, severity):
    db.add(Event(monitor_id=monitor.id, kind=kind, severity=severity))
    if kind == "closed":
        db.execute(
            delete(Delivery).where(
                Delivery.monitor_id == monitor.id, (Delivery.body.like("Reminder %") | Delivery.body.like("Opened %"))
            )
        )
    for channel in db.scalars(select(Channel)):
        db.add(
            Delivery(
                monitor_id=monitor.id,
                channel=channel.id,
                body=f"{kind.title()} [{severity}] {monitor.name}",
                due=time.time(),
            )
        )


def send(d: Destination, text: str):
    if d.kind == "email":
        msg = EmailMessage()
        msg["Subject"] = "PulseWatch incident"
        msg["From"] = d.sender
        msg["To"] = d.recipient
        msg.set_content(text)
        with smtplib.SMTP_SSL(d.host, d.port, timeout=8, context=ssl.create_default_context()) as smtp:
            if d.username:
                smtp.login(d.username, d.password)
            smtp.send_message(msg)
        return
    url = d.url
    payload: dict[str, object] = {"text": text}
    if d.kind == "telegram":
        url = f"https://api.telegram.org/bot{d.token}/sendMessage"
        payload["chat_id"] = d.chat_id
    if d.kind == "discord":
        payload = {"content": text, "allowed_mentions": {"parse": []}}
    if d.kind == "slack":
        payload = {"text": text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")}
    if not url.startswith("https://"):
        raise ValueError("Use HTTPS")
    httpx.post(url, json=payload, timeout=8, trust_env=False).raise_for_status()


def quiet(d, hour):
    return (hour - d.quiet_start) % 24 < (d.quiet_end - d.quiet_start) % 24


def dispatch():
    with SessionLocal() as db:
        ids = list(db.scalars(select(Delivery.id).where(Delivery.due <= time.time()).order_by(Delivery.id).limit(50)))
    for ident in ids:
        with SessionLocal() as db:
            from sqlalchemy import update

            claimed = db.execute(
                update(Delivery).where(Delivery.id == ident, Delivery.due <= time.time()).values(due=time.time() + 120)
            )
            db.commit()
            if not cast(CursorResult, claimed).rowcount:
                continue
            item = db.get(Delivery, ident)
            if not item:
                continue
            try:
                dest = decode(db.get(Channel, item.channel))
                if quiet(dest, datetime.now(timezone.utc).hour):
                    item.due = time.time() + 60
                elif item.body.startswith("Opened ") and dest.escalate_minutes:
                    item.due = time.time() + 60 * dest.escalate_minutes
                    item.body = item.body.replace("Opened ", "Reminder ", 1)
                elif item.body.startswith("Closed ") and dest.escalate_minutes:
                    db.delete(item)
                else:
                    send(dest, item.body)
                    if dest.repeat_minutes and not item.body.startswith("Closed "):
                        item.body = item.body.replace("Opened ", "Reminder ", 1)
                        item.due = time.time() + 60 * dest.repeat_minutes
                        item.attempts = 0
                    else:
                        db.delete(item)
            except Exception:
                logging.warning("Delivery %d failed", ident)
                item.attempts += 1
                item.due = time.time() + min(3600, 30 * 2 ** min(7, item.attempts))
            db.commit()


if __name__ == "__main__":
    try:
        configure(sys.stdin.read())
    except Exception:
        sys.exit("Invalid channel file, encryption key or database configuration.")
