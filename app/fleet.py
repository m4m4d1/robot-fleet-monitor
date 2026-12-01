"""Utilisation, stuck detection, queue statistics and alerts.

Utilisation is the share of telemetry snapshots in which a robot was doing useful work (moving
or picking). A robot is "stuck" when it reports `moving` but its position has not changed by
more than STUCK_TOLERANCE metres for STUCK_MINUTES. Alerts are episodes: they start when a
condition becomes true and end when it clears, so a robot in error for twenty minutes is one
alert, not twenty.
"""
from datetime import datetime, timedelta

from .config import (BUSY_STATES, CRITICAL_BATTERY, ERROR_CODES, LOW_BATTERY, QUEUE_LIMIT, QUEUE_WAIT_MINUTES,
                     STATES, STUCK_MINUTES, TASK_KINDS)

STUCK_TOLERANCE = 0.3  # metres


def ts(value) -> datetime:
    return value if isinstance(value, datetime) else datetime.fromisoformat(value)


def utilisation(snaps: list[dict]) -> float | None:
    """Percentage of snapshots spent moving or picking."""
    if not snaps:
        return None
    return round(100 * sum(1 for s in snaps if s["state"] in BUSY_STATES) / len(snaps), 1)


def _same_place(a: dict, b: dict) -> bool:
    return abs(a["x"] - b["x"]) <= STUCK_TOLERANCE and abs(a["y"] - b["y"]) <= STUCK_TOLERANCE


def stuck_minutes(snaps: list[dict]) -> float:
    """How long the robot has been 'moving' without changing place, up to its latest snapshot."""
    if not snaps or snaps[-1]["state"] != "moving":
        return 0.0
    last = snaps[-1]
    first = last
    for s in reversed(snaps[:-1]):
        if s["state"] != "moving" or not _same_place(s, last):
            break
        first = s
    return round((ts(last["timestamp"]) - ts(first["timestamp"])).total_seconds() / 60, 1)


def flags(latest: dict | None, stuck: float) -> list[str]:
    if not latest:
        return ["offline"]
    out = []
    if latest["state"] == "error":
        out.append("error")
    if latest["battery"] < LOW_BATTERY and latest["state"] != "charging":
        out.append("critical_battery" if latest["battery"] < CRITICAL_BATTERY else "low_battery")
    if stuck >= STUCK_MINUTES:
        out.append("stuck")
    return out


def robot_view(robot: dict, latest: dict | None, snaps: list[dict], done: int) -> dict:
    stuck = stuck_minutes(snaps)
    state = latest["state"] if latest else None
    return {
        **robot,
        "latest": latest,
        "state": state,
        "state_label": {"en": STATES[state]["en"], "id": STATES[state]["id"]} if state else None,
        "error": {"code": latest["error_code"], **ERROR_CODES[latest["error_code"]]}
        if latest and latest["error_code"] else None,
        "utilisation": utilisation(snaps),
        "tasks_done": done,
        "stuck_minutes": stuck,
        "flags": flags(latest, stuck),
    }


def _episodes(rows: list[dict], test, value) -> list[dict]:
    """Runs of consecutive rows where `test(row)` holds: start, end (None if still on) and values."""
    out, current = [], None
    for row in rows:
        if test(row):
            if current is None:
                current = {"start": row["timestamp"], "end": None, "values": []}
                out.append(current)
            current["values"].append(value(row))
        elif current is not None:
            current["end"] = row["timestamp"]
            current = None
    return out


def _stuck_runs(snaps: list[dict]) -> list[dict]:
    out, anchor, current = [], None, None
    for s in snaps:
        if s["state"] == "moving" and anchor is not None and _same_place(s, anchor):
            minutes = (ts(s["timestamp"]) - ts(anchor["timestamp"])).total_seconds() / 60
            if minutes >= STUCK_MINUTES:
                if current is None:
                    current = {"start": anchor["timestamp"], "end": None, "values": []}
                    out.append(current)
                current["values"].append(round(minutes, 1))
            continue
        if current is not None:
            current["end"] = s["timestamp"]
            current = None
        anchor = s if s["state"] == "moving" else None
    return out


def alerts(snaps: list[dict], queue_rows: list[dict]) -> list[dict]:
    """Low battery, error, stuck and backlog episodes found in the given history, newest first."""
    by_robot: dict[str, list[dict]] = {}
    for s in snaps:
        by_robot.setdefault(s["robot_id"], []).append(s)
    out = []

    def add(kind, robot_id, ep, severity, **extra):
        out.append({"kind": kind, "robot_id": robot_id, "severity": severity, "start": ep["start"],
                    "end": ep["end"], "active": ep["end"] is None, "timestamp": ep["start"], **extra})

    for rid, rows in by_robot.items():
        for ep in _episodes(rows, lambda r: r["battery"] < LOW_BATTERY and r["state"] != "charging",
                            lambda r: r["battery"]):
            low = min(ep["values"])
            add("low_battery", rid, ep, "high" if low < CRITICAL_BATTERY else "medium", battery=low)
        for ep in _episodes(rows, lambda r: r["state"] == "error", lambda r: r["error_code"]):
            code = ep["values"][0]
            add("error", rid, ep, "high", code=code, label=ERROR_CODES.get(code))
        for ep in _stuck_runs(rows):
            add("stuck", rid, ep, "medium", minutes=max(ep["values"]))
    for ep in _episodes(queue_rows,
                        lambda q: q["queued"] > QUEUE_LIMIT or q["oldest_wait_s"] > QUEUE_WAIT_MINUTES * 60,
                        lambda q: (q["queued"], q["oldest_wait_s"])):
        add("backlog", None, ep, "medium", queued=max(v[0] for v in ep["values"]),
            wait_minutes=round(max(v[1] for v in ep["values"]) / 60, 1))
    return sorted(out, key=lambda a: (a["active"], str(a["timestamp"])), reverse=True)


def task_view(task: dict, now: datetime) -> dict:
    created = ts(task["created_at"])
    end = ts(task["completed_at"]) if task.get("completed_at") else now
    started = ts(task["assigned_at"]) if task.get("assigned_at") else None
    return {**task, "kind_label": TASK_KINDS[task["kind"]],
            "wait_minutes": round(((started or now) - created).total_seconds() / 60, 1),
            "age_minutes": round((end - created).total_seconds() / 60, 1)}


def throughput(queue_rows: list[dict], bucket_minutes: int = 15) -> list[dict]:
    """Tasks completed, queue length and longest wait per time bucket."""
    out: dict[str, dict] = {}
    for q in queue_rows:
        t = ts(q["timestamp"])
        start = t - timedelta(minutes=t.minute % bucket_minutes, seconds=t.second)
        key = start.isoformat(timespec="seconds")
        b = out.setdefault(key, {"start": key, "completed": 0, "queued_max": 0, "queued_avg": 0.0,
                                 "oldest_wait_max_min": 0.0, "_n": 0})
        b["completed"] += q["completed"]
        b["queued_max"] = max(b["queued_max"], q["queued"])
        b["queued_avg"] += q["queued"]
        b["oldest_wait_max_min"] = max(b["oldest_wait_max_min"], round(q["oldest_wait_s"] / 60, 1))
        b["_n"] += 1
    for b in out.values():
        b["queued_avg"] = round(b["queued_avg"] / b.pop("_n"), 1)
    return list(out.values())
