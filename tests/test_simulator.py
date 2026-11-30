from datetime import datetime, timedelta, timezone

from app import db, simulator
from app.config import AISLES_X, FLOOR, RACKS, ROBOTS, STATES

START = datetime(2026, 10, 26, 1, tzinfo=timezone.utc)  # 08:00 WIB, the morning ramp-up


def run(hours: float, seed: int = 1) -> dict:
    return simulator.Fleet(START, seed).run(START + timedelta(hours=hours))


def test_one_snapshot_per_robot_per_minute():
    result = run(2)
    assert len(result["telemetry"]) == 120 * len(ROBOTS)
    assert len(result["queue"]) == 120


def test_robots_stay_on_the_floor_and_out_of_the_racks():
    for r in run(6, seed=2)["telemetry"]:
        assert r["state"] in STATES
        assert 0 <= r["x"] <= FLOOR["width"] and 0 <= r["y"] <= FLOOR["height"]
        assert 0 <= r["battery"] <= 100
        for rack in RACKS:
            inside = rack["x"] < r["x"] < rack["x"] + rack["w"] and rack["y"] < r["y"] < rack["y"] + rack["h"]
            assert not inside, (r, rack)
        assert (r["state"] == "error") == (r["error_code"] is not None)


def test_route_follows_aisles():
    path = simulator.route((AISLES_X[0], 8.0), (AISLES_X[3], 20.0))
    assert path == [(AISLES_X[0], 15), (AISLES_X[3], 15), (AISLES_X[3], 20.0)]
    assert simulator.route((6.0, 5.0), (6.0, 9.0)) == [(6.0, 9.0)]


def test_tasks_get_done_and_charging_happens():
    result = run(8, seed=3)
    done = [t for t in result["tasks"] if t["status"] == "done"]
    assert len(done) > 500
    assert all(t["created_at"] <= t["assigned_at"] <= t["completed_at"] for t in done)
    states = {r["state"] for r in result["telemetry"]}
    assert {"idle", "moving", "picking", "charging"} <= states


def test_same_seed_same_history():
    assert run(1, seed=5)["telemetry"] == run(1, seed=5)["telemetry"]


def test_backfill_and_restore():
    n = simulator.backfill(hours=2)
    assert n == 120 * len(ROBOTS)
    assert db.count() == n
    assert set(db.latest_by_robot()) == {r["id"] for r in ROBOTS}
    fleet = simulator.Fleet.restore(seed=1)
    assert fleet.task_number == db.max_task_number() > 0
    result = fleet.run(fleet.t + timedelta(minutes=5), snapshot_every=None)
    assert len(result["telemetry"]) == len(ROBOTS)
