import secrets
import time
from collections import Counter
from hashlib import sha256
from threading import Lock
from typing import Literal, cast

import pyotp
from cryptography.fernet import Fernet
from fastapi import APIRouter, Depends, Header, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select, update
from sqlalchemy.engine import CursorResult
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models import Account, Audit


def cipher():
    if not settings.encryption_key:
        raise HTTPException(503, "Set PULSEWATCH_ENCRYPTION_KEY first")
    return Fernet(settings.encryption_key.encode())


def digest(key: str) -> str:
    return sha256(key.encode()).hexdigest()


lock = Lock()
requests: Counter[str] = Counter()
window = 0


def require_api_key(
    request: Request,
    x_api_key: str | None = Header(None),
    x_otp: str | None = Header(None),
    db: Session = Depends(get_db),
):
    global window
    ip = request.client.host if request.client else "unknown"
    with lock:
        minute = int(time.time() / 60)
        if window != minute:
            requests.clear()
            window = minute
        requests[ip] += 1
        if requests[ip] > settings.rate_limit:
            raise HTTPException(429, "Try again next minute")
    key = x_api_key or ""
    if not key:
        raise HTTPException(401, "API key required")
    if settings.api_key and secrets.compare_digest(key.encode(), settings.api_key.encode()):
        name, role = "bootstrap", "admin"
    else:
        user = db.scalar(select(Account).where(Account.digest == digest(key)))
        if not user:
            raise HTTPException(401, "Invalid API key")
        name, role = user.name, user.role
        if user.factor:
            slot = int(time.time() / 30)
            otp = pyotp.TOTP(cipher().decrypt(user.factor.encode()).decode())
            if not x_otp or not otp.verify(x_otp):
                raise HTTPException(401, "Current OTP required")
            claimed = db.execute(
                update(Account).where(Account.id == user.id, Account.last_slot < slot).values(last_slot=slot)
            )
            if not cast(CursorResult, claimed).rowcount:
                raise HTTPException(401, "OTP already used")
            db.commit()
    write = request.method not in {"GET", "HEAD"}
    admin = request.scope["route"].path.startswith(("/api/v1/admin", "/api/v1/ai"))
    if (admin and role != "admin") or (write and role == "viewer"):
        raise HTTPException(403, "Insufficient role")
    if write:
        db.add(Audit(actor=name, action=request.method + " " + request.url.path[:240]))
        db.commit()


router = APIRouter(prefix="/api/v1/admin", dependencies=[Depends(require_api_key)])


class NewUser(BaseModel):
    name: str = Field(min_length=1, max_length=80, pattern=r"^[a-zA-Z0-9_.-]+$")
    role: Literal["admin", "editor", "viewer"]
    totp: bool = False


@router.post("/users", status_code=201)
def issue(user: NewUser, db: Session = Depends(get_db)):
    if user.name == "bootstrap" or db.scalar(select(Account).where(Account.name == user.name)):
        raise HTTPException(409, "Name taken")
    key = secrets.token_urlsafe(32)
    seed = pyotp.random_base32() if user.totp else None
    account = Account(
        name=user.name,
        role=user.role,
        digest=digest(key),
        factor=cipher().encrypt(seed.encode()).decode() if seed else None,
    )
    db.add(account)
    db.commit()
    return {"id": account.id, "api_key": key, "totp_seed": seed}


@router.get("/users")
def users(db: Session = Depends(get_db)):
    return [dict(id=a.id, name=a.name, role=a.role, totp=bool(a.factor)) for a in db.scalars(select(Account))]


@router.delete("/users/{account_id}")
def revoke(account_id: int, db: Session = Depends(get_db)):
    account = db.get(Account, account_id)
    if not account:
        raise HTTPException(404, "User missing")
    db.delete(account)
    db.commit()
    return {"revoked": account_id}


@router.get("/audit")
def audit(db: Session = Depends(get_db)):
    return db.scalars(select(Audit).order_by(Audit.id.desc()).limit(500)).all()
