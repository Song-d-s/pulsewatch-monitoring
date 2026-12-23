"""Submit a synthetic incident to a local PulseWatch instance."""

from uuid import uuid4

import httpx

from app.config import settings

key = settings.api_key
headers = {"X-API-Key": key} if key else {}
with httpx.Client(base_url="http://127.0.0.1:8000/api/v1/", headers=headers, trust_env=False) as api:
    for label, samples in {
        "Checkout": [(503, 25), (502, 30), (200, 85)],
        "Catalog": [(200, 1300), (200, 1250)],
        "Search": [(503, 40), (503, 50)],
    }.items():
        name = f"{label} demo {uuid4().hex[:6]}"
        monitor = api.post("monitors", json={"name": name, "target_url": "https://example.com"})
        mid = monitor.raise_for_status().json()["id"]
        for code, latency in samples:
            api.post(f"monitors/{mid}/metrics", json={"status_code": code, "latency_ms": latency}).raise_for_status()
        print(f"{name} (id {mid}) last reported HTTP {code} in {latency} ms")
