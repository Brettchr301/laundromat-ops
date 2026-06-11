"""Tests for the health endpoint and app creation."""
import pytest
from unittest.mock import patch, AsyncMock, MagicMock
from contextlib import asynccontextmanager


@asynccontextmanager
async def _noop_lifespan(app):
    yield


@pytest.fixture
def test_client():
    """Create a TestClient with mocked scheduler lifespan."""
    with patch("app.main.scheduler_lifespan", _noop_lifespan):
        # Re-import to pick up the mock
        import importlib
        import app.main
        importlib.reload(app.main)
        from fastapi.testclient import TestClient
        client = TestClient(app.main.create_app())
        yield client


def test_health_endpoint(test_client):
    resp = test_client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["service"] == "laundromat-ops"


def test_app_creates_successfully(test_client):
    """Verify FastAPI app is created with correct metadata."""
    app = test_client.app
    assert app.title == "LaundroMatOps"
    assert app.version == "0.1.0"


def test_openapi_schema_exists(test_client):
    resp = test_client.get("/openapi.json")
    assert resp.status_code == 200
    schema = resp.json()
    assert "openapi" in schema
    assert "paths" in schema
    assert schema["info"]["title"] == "LaundroMatOps"
