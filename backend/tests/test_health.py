from unittest import mock

from fastapi.testclient import TestClient

from app import models
from app.main import app


def test_health() -> None:
    with TestClient(app) as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_start_adds_new_test_case_columns() -> None:
    """The stand has no migrations: the app adds new columns itself on start."""
    with mock.patch.object(
        models, "sync_test_case_columns", wraps=models.sync_test_case_columns
    ) as sync:
        with TestClient(app):
            pass
    sync.assert_called_once()
