from fastapi.testclient import TestClient

from app.main import app


def test_health() -> None:
    with TestClient(app) as client:
        response = client.get("/api/health")
    assert response.status_code == 200
    assert response.json() == {"ok": True}


def test_httpx_does_not_log_request_urls() -> None:
    import logging

    # a Moodle file URL carries the web service token
    assert logging.getLogger("httpx").level == logging.WARNING  # not inherited
