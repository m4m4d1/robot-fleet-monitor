from datetime import datetime, timedelta, timezone

from app import fleet

T0 = datetime(2026, 10, 26, 3, tzinfo=timezone.utc)


def snap(minute, state="moving", x=6.0, y=10.0, battery=60.0, robot="AMR-01", code=None):
    return {"robot_id": robot, "timestamp": (T0 + timedelta(minutes=minute)).isoformat(timespec="seconds"),
            "state": state, "x": x, "y": y, "battery": battery, "task_id": None, "error_code": code}


def test_utilisation_counts_moving_and_picking():
    snaps = [snap(0), snap(1, "picking"), snap(2, "idle"), snap(3, "charging")]
    assert fleet.utilisation(snaps) == 50.0
    assert fleet.utilisation([]) is None


def test_stuck_minutes_only_while_moving_in_place():
    moving = [snap(0, y=8), snap(1, y=10), snap(2, y=10), snap(3, y=10.1), snap(4, y=10)]
    assert fleet.stuck_minutes(moving) == 3.0
    assert fleet.stuck_minutes(moving + [snap(5, "picking")]) == 0.0
    assert fleet.stuck_minutes([snap(0, y=8), snap(1, y=12)]) == 0.0


def test_flags():
    assert fleet.flags(snap(0, battery=15), 0) == ["low_battery"]
    assert fleet.flags(snap(0, battery=5), 0) == ["critical_battery"]
    assert fleet.flags(snap(0, "charging", battery=5), 0) == []
    assert fleet.flags(snap(0, "error", code="E-LOC"), 0) == ["error"]
    assert fleet.flags(snap(0), 4) == ["stuck"]
    assert fleet.flags(None, 0) == ["offline"]


def test_alert_episodes():
    snaps = [snap(0), snap(1, "error", code="E-BUMP"), snap(2, "error", code="E-BUMP"), snap(3, "idle"),
             snap(4, "idle", battery=18), snap(5, "idle", battery=9),
             snap(0, robot="AMR-02", y=10), snap(2, robot="AMR-02", y=10), snap(4, robot="AMR-02", y=10)]
    queue = [{"timestamp": snap(m)["timestamp"], "queued": q, "active": 10, "oldest_wait_s": 60, "completed": 3}
             for m, q in enumerate([5, 40, 45, 12])]
    hits = fleet.alerts(snaps, queue)
    kinds = sorted(a["kind"] for a in hits)
    assert kinds == ["backlog", "error", "low_battery", "stuck"]
    err = next(a for a in hits if a["kind"] == "error")
    assert err["code"] == "E-BUMP" and not err["active"] and err["end"] == snap(3)["timestamp"]
    low = next(a for a in hits if a["kind"] == "low_battery")
    assert low["active"] and low["battery"] == 9 and low["severity"] == "high"
    stuck = next(a for a in hits if a["kind"] == "stuck")
    assert stuck["robot_id"] == "AMR-02" and stuck["minutes"] == 4.0
    backlog = next(a for a in hits if a["kind"] == "backlog")
    assert backlog["queued"] == 45 and not backlog["active"]
    assert hits[0]["active"]


def test_throughput_buckets():
    queue = [{"timestamp": (T0 + timedelta(minutes=m)).isoformat(), "queued": m, "active": 5,
              "oldest_wait_s": 120, "completed": 2} for m in range(30)]
    buckets = fleet.throughput(queue, 15)
    assert len(buckets) == 2
    assert buckets[0]["completed"] == 30 and buckets[0]["queued_max"] == 14
    assert buckets[1]["oldest_wait_max_min"] == 2.0
