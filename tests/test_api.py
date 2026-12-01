from fastapi.testclient import TestClient

from app import simulator
from app.config import ROBOTS
from app.main import app


def client() -> TestClient:
    simulator.backfill(hours=3)
    return TestClient(app)


def test_health_and_meta():
    with client() as c:
        body = c.get("/api/health").json()
        assert body["status"] == "ok" and body["telemetry"] == 180 * len(ROBOTS)
        meta = c.get("/api/meta").json()
        assert len(meta["racks"]) == 20 and len(meta["docks"]) == 6 and len(meta["stations"]) == 4


def test_robots_have_state_battery_and_utilisation():
    with client() as c:
        robots = c.get("/api/robots").json()
        assert len(robots) == len(ROBOTS)
        for r in robots:
            assert r["state"] in {"idle", "moving", "picking", "charging", "error"}
            assert 0 <= r["latest"]["battery"] <= 100
            assert 0 <= r["utilisation"] <= 100
        assert sum(r["tasks_done"] for r in robots) > 50


def test_robot_detail_history_and_unknown_robot():
    with client() as c:
        body = c.get("/api/robots/AMR-04").json()
        assert body["model"] == "Badak-H"
        hist = c.get("/api/robots/AMR-04/history?hours=2&every=5").json()
        assert 23 <= len(hist) <= 25
        assert c.get("/api/robots/AMR-99").status_code == 404


def test_tasks_and_queue_history():
    with client() as c:
        open_tasks = c.get("/api/tasks").json()
        assert all(t["status"] in {"queued", "active"} for t in open_tasks)
        done = c.get("/api/tasks?status=done&limit=20").json()
        assert len(done) == 20 and all(t["completed_at"] for t in done)
        buckets = c.get("/api/queue/history?hours=2&bucket=15").json()
        assert 8 <= len(buckets) <= 9
        assert c.get("/api/tasks?status=bogus").status_code == 422


def test_summary_and_alerts():
    with client() as c:
        body = c.get("/api/summary").json()
        assert body["reporting"] == len(ROBOTS)
        assert sum(body["state_counts"].values()) == len(ROBOTS)
        assert body["tasks_done_24h"] >= body["tasks_done_1h"] > 0
        alerts = c.get("/api/alerts?hours=24").json()
        assert len(alerts) == body["alerts_24h"]
        assert all(a["kind"] in {"low_battery", "error", "stuck", "backlog"} for a in alerts)
