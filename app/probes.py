"""Operator-defined probes. Network destinations never come from request bodies."""

import socket
import ssl
import time
from datetime import datetime, timezone
from typing import Literal
from urllib.parse import urlsplit

import dns.resolver
import httpx
from pydantic import BaseModel, Field

from app.schemas import MetricIn


class Policy(BaseModel):
    kind: Literal["http", "tcp", "dns", "tls", "domain", "heartbeat"] = "http"
    method: Literal["GET", "POST"] = "GET"
    body: str | None = None
    headers: dict[str, str] = {}
    keyword: str = ""
    timeout: float = Field(default=5, gt=0, le=15)
    retries: int = Field(default=0, ge=0, le=2)
    days: int = Field(default=14, ge=0)
    expected: int | None = None


def check(url: str, p: Policy) -> int:
    target = urlsplit(url)
    host = target.hostname
    if not host:
        return 0
    port = target.port or (443 if target.scheme == "https" else 80)
    if p.kind == "dns":
        return 200 if dns.resolver.resolve(host, "A", lifetime=p.timeout) else 0
    if p.kind in ("tcp", "tls"):
        with socket.create_connection((host, port), timeout=p.timeout) as sock:
            if p.kind == "tcp":
                return 200
            with ssl.create_default_context().wrap_socket(sock, server_hostname=host) as tls:
                expires = ssl.cert_time_to_seconds(str((tls.getpeercert() or {})["notAfter"]))
                return 200 if expires - time.time() > p.days * 86400 else 503
    if p.kind == "domain":
        # RDAP endpoint supplied by the operator for the specific registry.
        if target.scheme != "https":
            return 0
        data = httpx.get(url, timeout=p.timeout, trust_env=False).raise_for_status().json()
        event = next(e for e in data["events"] if e["eventAction"] == "expiration")
        expiry = datetime.fromisoformat(event["eventDate"])
        return 200 if (expiry - datetime.now(timezone.utc)).days >= p.days else 503
    with httpx.Client(timeout=p.timeout, follow_redirects=False, trust_env=False) as client:
        with client.stream(
            p.method, url, headers={"Accept-Encoding": "identity", **p.headers}, content=p.body
        ) as response:
            if p.expected and response.status_code != p.expected:
                return 503
            if p.keyword:
                content = bytearray()
                for chunk in response.iter_raw(chunk_size=8192):
                    content.extend(chunk)
                    if len(content) >= 1048576:
                        break
                if p.keyword.encode() not in content:
                    return 503
            return response.status_code


def run(url: str, p: Policy) -> MetricIn:
    start = time.monotonic()
    for _ in range(p.retries + 1):
        try:
            status = check(url, p)
        except Exception:
            status = 0
        if 100 <= status < 500:
            break
    return MetricIn(status_code=status, latency_ms=(time.monotonic() - start) * 1000)
