from unittest import mock

from fastapi.testclient import TestClient

from app import models
from app.main import app


def test_health() -> None:
    with TestClient(app) as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_start_brings_the_schema_up() -> None:
    """The stand has no migrations: the app brings the schema up itself on start,
    with the same function as the worker."""
    with mock.patch.object(models, "sync_schema", wraps=models.sync_schema) as sync:
        with TestClient(app):
            pass
    sync.assert_called_once()


def test_httpx_does_not_log_request_urls() -> None:
    import logging

    # a Moodle file URL carries the web service token
    assert logging.getLogger("httpx").level == logging.WARNING  # not inherited
