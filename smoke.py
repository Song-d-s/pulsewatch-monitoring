"""Chromium smoke test for CI. Requires Playwright and Chromium."""

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import httpx
from playwright.sync_api import sync_playwright

with tempfile.TemporaryDirectory() as tmp:
    env = dict(
        os.environ,
        PULSEWATCH_API_KEY="ci-browser",
        PULSEWATCH_PUBLIC_IDS="[1]",
        PULSEWATCH_DATABASE_URL=f"sqlite:///{Path(tmp).as_posix()}/smoke.db",
    )
    server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.main:app", "--port", "8765"], env=env)
    try:
        url = "http://127.0.0.1:8765"
        with httpx.Client(base_url=url, headers={"X-API-Key": "ci-browser"}, trust_env=False) as api:
            for _ in range(100):
                try:
                    api.get("/ready").raise_for_status()
                    break
                except httpx.ConnectError:
                    time.sleep(0.2)
            for name in ["Catalog", "Private"]:
                api.post(
                    "/api/v1/monitors", json={"name": name, "target_url": "https://example.org"}
                ).raise_for_status()
            for latency in (20, 50, 80):
                api.post(
                    "/api/v1/monitors/1/metrics", json={"status_code": 200, "latency_ms": latency}
                ).raise_for_status()
        with sync_playwright() as p:
            browser = p.chromium.launch()
            page = browser.new_page()
            page.goto(url)
            page.fill("#key", "ci-browser")
            page.click("#login button")
            page.wait_for_selector("#list svg", timeout=7000)
            assert "Private" in page.inner_text("#list")
            page.click("summary")
            page.fill("#name", "Check from browser")
            page.fill("#url", "https://example.org/app")
            page.click("#create button")
            page.get_by_text("Check from browser", exact=True).wait_for(timeout=7000)
            page.click("#theme")
            page.click("#logout")
            assert not page.inner_text("#list")
            page.set_viewport_size({"width": 375, "height": 800})
            page.goto(url + "/status")
            page.get_by_text("Catalog", exact=False).wait_for(timeout=7000)
            assert "Private" not in page.inner_text("body")
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            browser.close()
    finally:
        server.terminate()
        server.wait(timeout=15)
