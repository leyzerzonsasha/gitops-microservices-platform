from fastapi.testclient import TestClient

from main import app, chaos_state

client = TestClient(app)


def test_health_and_version() -> None:
    assert client.get("/healthz").status_code == 200
    assert client.get("/readyz").status_code == 200
    ver = client.get("/version")
    assert ver.status_code == 200
    assert ver.json()["service"] == "order-api"


def test_orders_and_metrics_increment() -> None:
    chaos_state["error_rate"] = 0.0
    chaos_state["latency_ms"] = 0

    resp = client.get("/api/orders")
    assert resp.status_code == 200
    assert len(resp.json()["orders"]) == 2

    metrics_resp = client.get("/metrics")
    assert metrics_resp.status_code == 200
    assert "http_requests_total" in metrics_resp.text


def test_chaos_injection_forces_500() -> None:
    try:
        cfg = client.post("/chaos?error_rate=1.0&latency_ms=0")
        assert cfg.status_code == 200
        assert client.get("/api/orders").status_code == 500
    finally:
        chaos_state["error_rate"] = 0.0