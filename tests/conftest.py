import os
import tempfile

_temp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
os.environ["PULSEWATCH_DATABASE_URL"] = f"sqlite:///{_temp.name}/test.db"
os.environ["PULSEWATCH_API_KEY"] = "test-only"
os.environ["PULSEWATCH_ALERT_LATENCY_MS"] = "1000"

import pytest
from fastapi.testclient import TestClient

from app.database import Base, engine
from app.main import app


@pytest.fixture()
def client(monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "api_key", "unit")
    Base.metadata.drop_all(bind=engine)
    monkeypatch.setattr(settings, "confirmations", 1)
    monkeypatch.setattr(settings, "rate_limit", 10000)
    Base.metadata.create_all(bind=engine)
    with TestClient(app, headers={"X-API-Key": "unit"}) as c:
        yield c
    Base.metadata.drop_all(bind=engine)
