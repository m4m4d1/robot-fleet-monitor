from fastapi.testclient import TestClient

from app.main import app

GOOD = {"robot_id": "AMR-03", "state": "moving", "x": 10.0, "y": 15.0, "battery": 64.5, "task_id": "T000123"}


def test_ingest_stores_a_report():
    with TestClient(app) as c:
        res = c.post("/api/telemetry", json=GOOD)
        assert res.status_code == 201
        assert res.json()["flags"] == []
        robot = c.get("/api/robots/AMR-03").json()
        assert robot["latest"]["battery"] == 64.5 and robot["state"] == "moving"


def test_ingest_flags_error_and_low_battery():
    with TestClient(app) as c:
        body = c.post("/api/telemetry", json={**GOOD, "state": "error", "error_code": "E-LOC", "battery": 8}).json()
        assert set(body["flags"]) == {"error", "critical_battery"}
        assert body["error"]["code"] == "E-LOC"
        alerts = c.get("/api/alerts").json()
        assert {a["kind"] for a in alerts} == {"error", "low_battery"}
        assert all(a["active"] for a in alerts)


def test_stuck_robot_is_detected_from_reports():
    with TestClient(app) as c:
        for minute in range(5):
            c.post("/api/telemetry", json={**GOOD, "timestamp": f"2099-01-01T00:0{minute}:00+00:00"})
        robot = c.get("/api/robots/AMR-03").json()
        assert robot["stuck_minutes"] == 4.0 and "stuck" in robot["flags"]


def test_ingest_validates_input():
    with TestClient(app) as c:
        assert c.post("/api/telemetry", json={**GOOD, "robot_id": "AMR-77"}).status_code == 422
        assert c.post("/api/telemetry", json={**GOOD, "state": "dancing"}).status_code == 422
        assert c.post("/api/telemetry", json={**GOOD, "battery": 120}).status_code == 422
        assert c.post("/api/telemetry", json={**GOOD, "x": 60}).status_code == 422
        assert c.post("/api/telemetry", json={**GOOD, "state": "error"}).status_code == 422
        assert c.post("/api/telemetry", json={**GOOD, "state": "error", "error_code": "E-NOPE"}).status_code == 422


def test_api_key_is_enforced_when_set(monkeypatch):
    monkeypatch.setenv("RF_API_KEY", "secret")
    with TestClient(app) as c:
        assert c.post("/api/telemetry", json=GOOD).status_code == 401
        assert c.post("/api/telemetry", json=GOOD, headers={"X-API-Key": "secret"}).status_code == 201
