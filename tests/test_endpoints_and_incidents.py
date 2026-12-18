from fastapi.testclient import TestClient
import httpx

from app.services.monitor_service import MonitorService


class _FakeResponse:
    def __init__(self, status_code: int) -> None:
        self.status_code = status_code


def test_create_list_get_update_delete_endpoint(client: TestClient) -> None:
    payload = {
        "name": "API Pagamentos",
        "url": "https://example.com/health",
        "method": "GET",
        "expected_status": 200,
        "timeout_seconds": 3.0,
        "interval_seconds": 30,
        "is_active": True,
        "webhook_url": "https://hooks.example.com/alerts",
    }

    create_resp = client.post("/api/v1/endpoints", json=payload)
    assert create_resp.status_code == 201
    created = create_resp.json()
    endpoint_id = created["id"]
    assert created["name"] == "API Pagamentos"
    assert created["webhook_url"] == "https://hooks.example.com/alerts"

    list_resp = client.get("/api/v1/endpoints")
    assert list_resp.status_code == 200
    assert any(item["id"] == endpoint_id for item in list_resp.json())

    get_resp = client.get(f"/api/v1/endpoints/{endpoint_id}")
    assert get_resp.status_code == 200
    assert get_resp.json()["url"] == "https://example.com/health"

    patch_resp = client.patch(
        f"/api/v1/endpoints/{endpoint_id}",
        json={"expected_status": 204, "is_active": False},
    )
    assert patch_resp.status_code == 200
    assert patch_resp.json()["expected_status"] == 204
    assert patch_resp.json()["is_active"] is False

    delete_resp = client.delete(f"/api/v1/endpoints/{endpoint_id}")
    assert delete_resp.status_code in (200, 204)

    after_delete = client.get(f"/api/v1/endpoints/{endpoint_id}")
    assert after_delete.status_code == 404


def test_incident_lifecycle_webhook_alerts_and_metrics(
    client: TestClient,
    monkeypatch,
) -> None:
    sent_webhooks: list[tuple[str, dict]] = []

    class _FakeClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self) -> "_FakeClient":
            return self

        def __exit__(self, exc_type, exc, tb) -> None:
            return None

        def request(self, method: str, url: str) -> _FakeResponse:
            if "fail" in url:
                return _FakeResponse(503)
            return _FakeResponse(200)

        def post(self, url: str, json: dict | None = None, **kwargs) -> _FakeResponse:
            sent_webhooks.append((url, json or {}))
            return _FakeResponse(200)

    monkeypatch.setattr(httpx, "Client", _FakeClient)

    create_resp = client.post(
        "/api/v1/endpoints",
        json={
            "name": "Serviço Crítico",
            "url": "https://service.example.com/fail",
            "method": "GET",
            "expected_status": 200,
            "timeout_seconds": 2.0,
            "interval_seconds": 60,
            "is_active": True,
            "webhook_url": "https://webhook.example.com/notify",
        },
    )
    assert create_resp.status_code == 201
    endpoint_id = create_resp.json()["id"]

    fail_check = client.post(f"/api/v1/endpoints/{endpoint_id}/check")
    assert fail_check.status_code == 201
    assert fail_check.json()["is_success"] is False
    assert fail_check.json()["status_code"] == 503

    open_incidents = client.get(f"/api/v1/endpoints/{endpoint_id}/incidents?status=open")
    assert open_incidents.status_code == 200
    assert len(open_incidents.json()) == 1
    assert open_incidents.json()[0]["status"] == "open"
    assert len(sent_webhooks) == 1
    assert sent_webhooks[0][0] == "https://webhook.example.com/notify"
    assert sent_webhooks[0][1]["event"] == "incident.opened"

    patch_resp = client.patch(
        f"/api/v1/endpoints/{endpoint_id}",
        json={"url": "https://service.example.com/ok"},
    )
    assert patch_resp.status_code == 200

    ok_check = client.post(f"/api/v1/endpoints/{endpoint_id}/check")
    assert ok_check.status_code == 201
    assert ok_check.json()["is_success"] is True
    assert ok_check.json()["status_code"] == 200

    resolved_incidents = client.get(
        f"/api/v1/endpoints/{endpoint_id}/incidents?status=resolved"
    )
    assert resolved_incidents.status_code == 200
    assert len(resolved_incidents.json()) == 1
    assert resolved_incidents.json()[0]["status"] == "resolved"
    assert resolved_incidents.json()[0]["resolved_at"] is not None
    assert len(sent_webhooks) == 2
    assert sent_webhooks[1][1]["event"] == "incident.resolved"

    metrics_resp = client.get(f"/api/v1/endpoints/{endpoint_id}/metrics")
    assert metrics_resp.status_code == 200
    metrics = metrics_resp.json()
    assert metrics["total_checks"] == 2
    assert metrics["successful_checks"] == 1
    assert metrics["failed_checks"] == 1
    assert metrics["uptime_percentage"] == 50.0
    assert metrics["open_incidents"] == 0


def test_monitor_service_handles_timeout_exception(
    db_session,
    monkeypatch,
) -> None:
    class _TimeoutClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def __enter__(self) -> "_TimeoutClient":
            return self

        def __exit__(self, exc_type, exc, tb) -> None:
            return None

        def request(self, method: str, url: str) -> _FakeResponse:
            raise httpx.TimeoutException("request timed out")

    monkeypatch.setattr(httpx, "Client", _TimeoutClient)

    service = MonitorService(db_session)
    from app.schemas.endpoint import EndpointCreate

    endpoint = service.create_endpoint(
        EndpointCreate(
            name="Endpoint Lento",
            url="https://slow.example.com/health",
            method="GET",
            expected_status=200,
            timeout_seconds=1.0,
            interval_seconds=30,
            is_active=True,
        )
    )

    check = service.run_check(endpoint.id)
    assert check is not None
    assert check.is_success is False
    assert check.status_code is None
    assert "Timeout" in (check.error_message or "")
