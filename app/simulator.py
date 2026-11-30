"""Agent-based simulation of the robot fleet.

Orders arrive as tasks (bring a tote from a rack location to a pick station, or return one) at a
rate that follows the warehouse day: quiet at night, busy mid-morning and in the evening before
the courier cut-off, when the queue can outgrow the fleet. The fleet manager gives the oldest
task to the nearest free robot. Robots drive along the aisles at their model's speed, spend time
at the rack and at the station, drain their battery by state, and go to a free dock when they
fall below 25 %. During a backlog the manager lets robots keep working down to 15 %, which is
when low-battery alerts appear.

Things go wrong too: robots get blocked in traffic for a few minutes (and sometimes stop with an
obstacle error), lose localisation, hit a bumper or an emergency stop. Two robots have worn
batteries that drain twice as fast.

    python -m app.simulator --hours 24      # fill the database with a day of fleet history
"""
import argparse
import math
import random
from datetime import datetime, timedelta, timezone

from . import db
from .config import (AISLES_X, CHARGE_AT, CHARGE_UNTIL, CROSS_AISLES_Y, DOCKS, MODELS, QUEUE_LIMIT,
                     RACK_ZONES_Y, ROBOTS, STATIONS, WIB)

SEED = 42
DT = 10  # seconds per simulation step
DRAIN = {"moving": 0.28, "picking": 0.15, "idle": 0.04, "error": 0.05, "charging": 0.0}  # % per minute
CHARGE_RATE = 1.0  # % per minute below 80 %, half of that above
BASE_TASKS_PER_MIN = 3.2
HOURLY_PROFILE = [0.6, 0.5, 0.5, 0.5, 0.6, 0.7, 1.0, 1.1, 1.3, 1.6, 1.7, 1.5, 0.9, 1.1, 1.1,
                  1.0, 1.0, 1.1, 1.2, 1.6, 1.7, 1.5, 0.9, 0.7]  # by local hour (WIB)
ERROR_PER_MIN = 0.0012   # chance per moving minute
BLOCK_PER_MIN = 0.004    # chance per moving minute of being stuck in traffic
ERROR_WEIGHTS = {"E-LOC": 3, "E-ESTOP": 2, "E-BUMP": 3, "E-DRV": 1}
BACKLOG_MIN_BATTERY = 15.0

STATION_POINTS = {s["id"]: tuple(s["dock"]) for s in STATIONS}
DOCK_POINTS = {d["id"]: tuple(d["dock"]) for d in DOCKS}


def rack_location(rng: random.Random) -> str:
    aisle = rng.randrange(len(AISLES_X))
    y0, y1 = rng.choice(RACK_ZONES_Y)
    return f"A{aisle + 1:02d}-{rng.randint(y0 + 1, y1 - 1):02d}"


def point(location: str) -> tuple[float, float]:
    """Floor coordinates of a rack location (A03-11), pick station (PS-2) or dock (CD-1)."""
    if location in STATION_POINTS:
        return STATION_POINTS[location]
    if location in DOCK_POINTS:
        return DOCK_POINTS[location]
    aisle, y = location[1:].split("-")
    return float(AISLES_X[int(aisle) - 1]), float(y)


def route(a: tuple[float, float], b: tuple[float, float]) -> list[tuple[float, float]]:
    """Waypoints from a to b along the aisles: down the aisle, along a cross-aisle, up the next."""
    if abs(a[0] - b[0]) < 1e-6:
        return [b]
    yc = min(CROSS_AISLES_Y, key=lambda c: abs(a[1] - c) + abs(b[1] - c))
    return [(a[0], yc), (b[0], yc), b]


def poisson(lam: float, rng: random.Random) -> int:
    limit, k, p = math.exp(-lam), 0, 1.0
    while True:
        p *= rng.random()
        if p <= limit:
            return k
        k += 1


class Fleet:
    """The robots, the task queue and the clock."""

    def __init__(self, start: datetime, seed: int = SEED, task_number: int = 0):
        self.rng = random.Random(seed)
        self.t = start.replace(microsecond=0)
        self.task_number = task_number
        self.tasks: dict[str, dict] = {}
        self.queue: list[str] = []
        self.changed: set[str] = set()
        self.completed = 0
        self.robots = []
        spots = [d["dock"] for d in DOCKS] + [s["dock"] for s in STATIONS]
        for i, cfg in enumerate(ROBOTS):
            if i < len(spots):
                x, y = spots[i]
            else:
                x, y = AISLES_X[i % len(AISLES_X)], CROSS_AISLES_Y[i % 3]
            self.robots.append(self._robot(cfg, x, y, "idle", self.rng.uniform(55, 100)))
        for r, d in zip(self.robots, DOCKS):
            r["dock"] = d["id"]

    @staticmethod
    def _robot(cfg: dict, x: float, y: float, state: str, battery: float) -> dict:
        return {"id": cfg["id"], "model": cfg["model"], "speed": MODELS[cfg["model"]]["speed"],
                "health": cfg["battery_health"], "x": float(x), "y": float(y), "state": state,
                "battery": battery, "task": None, "phase": None, "path": [], "wait": 0.0,
                "error_code": None, "dock": None, "blocked": 0.0, "escalate": False}

    # ---- tasks -------------------------------------------------------------
    def new_task(self) -> None:
        self.task_number += 1
        tid = f"T{self.task_number:06d}"
        station = self.rng.choice(STATIONS)["id"]
        rack = rack_location(self.rng)
        kind = "pick" if self.rng.random() < 0.85 else "replenish"
        source, dest = (rack, station) if kind == "pick" else (station, rack)
        self.tasks[tid] = {"id": tid, "kind": kind, "created_at": self.t, "source": source, "dest": dest,
                           "robot_id": None, "assigned_at": None, "completed_at": None, "status": "queued"}
        self.queue.append(tid)
        self.changed.add(tid)

    def rate_per_min(self) -> float:
        return BASE_TASKS_PER_MIN * HOURLY_PROFILE[self.t.astimezone(WIB).hour]

    def assign(self) -> None:
        min_battery = BACKLOG_MIN_BATTERY if len(self.queue) > QUEUE_LIMIT else CHARGE_AT
        free = [r for r in self.robots
                if (r["state"] == "idle" and r["battery"] >= min_battery and not r["task"])
                or (r["state"] == "charging" and r["battery"] >= 80)]
        while self.queue and free:
            task = self.tasks[self.queue.pop(0)]
            sx, sy = point(task["source"])
            robot = min(free, key=lambda r: abs(r["x"] - sx) + abs(r["y"] - sy))
            free.remove(robot)
            task.update(robot_id=robot["id"], assigned_at=self.t, status="active")
            self.changed.add(task["id"])
            robot.update(task=task["id"], phase="to_source", state="moving", dock=None,
                         path=route((robot["x"], robot["y"]), (sx, sy)))

    # ---- robots ------------------------------------------------------------
    def _move(self, r: dict, dist: float) -> bool:
        """Advance along the path; True when the end is reached."""
        while dist > 0 and r["path"]:
            tx, ty = r["path"][0]
            dx, dy = tx - r["x"], ty - r["y"]
            d = abs(dx) + abs(dy)
            if d <= dist:
                r["x"], r["y"] = tx, ty
                r["path"].pop(0)
                dist -= d
            else:
                r["x"] += math.copysign(min(abs(dx), dist), dx) if dx else 0
                r["y"] += math.copysign(min(abs(dy), dist), dy) if dy else 0
                dist = 0
        return not r["path"]

    def _arrive(self, r: dict) -> None:
        rng = self.rng
        if r["phase"] == "to_source":
            slow = 1.4 if r["model"] == "Badak-H" else 1.0
            r.update(state="picking", phase="at_source", wait=rng.uniform(40, 120) * slow)
        elif r["phase"] == "to_dest":
            r.update(state="picking", phase="at_dest", wait=rng.uniform(25, 60))
        elif r["phase"] == "to_dock":
            r.update(state="charging", phase=None)
        else:
            r.update(state="idle", phase=None)

    def _robot_step(self, r: dict) -> None:
        rng, dt = self.rng, DT
        if r["state"] == "error":
            r["wait"] -= dt
            if r["wait"] <= 0:
                r["error_code"] = None
                r["state"] = "moving" if r["path"] else ("picking" if r["phase"] in ("at_source", "at_dest") else "idle")
                if r["state"] == "picking":
                    r["wait"] = 15
        elif r["state"] == "moving":
            if r["blocked"] > 0:
                r["blocked"] -= dt
                if r["blocked"] <= 0 and r["escalate"]:
                    r.update(state="error", error_code="E-OBST", wait=rng.uniform(120, 900), escalate=False)
            elif rng.random() < ERROR_PER_MIN * dt / 60:
                code = rng.choices(list(ERROR_WEIGHTS), weights=list(ERROR_WEIGHTS.values()))[0]
                r.update(state="error", error_code=code, wait=rng.uniform(180, 1200))
            elif rng.random() < BLOCK_PER_MIN * dt / 60:
                r["blocked"] = rng.uniform(60, 480)
                r["escalate"] = r["blocked"] > 300 and rng.random() < 0.6
            elif self._move(r, r["speed"] * dt):
                self._arrive(r)
        elif r["state"] == "picking":
            r["wait"] -= dt
            if r["wait"] <= 0:
                task = self.tasks[r["task"]]
                if r["phase"] == "at_source":
                    r.update(state="moving", phase="to_dest",
                             path=route((r["x"], r["y"]), point(task["dest"])))
                else:
                    task.update(status="done", completed_at=self.t)
                    self.changed.add(task["id"])
                    self.completed += 1
                    r.update(state="idle", phase=None, task=None)
        elif r["state"] == "charging":
            rate = CHARGE_RATE if r["battery"] < 80 else CHARGE_RATE / 2
            r["battery"] = min(100.0, r["battery"] + rate * dt / 60)
            if r["battery"] >= CHARGE_UNTIL:
                r["state"] = "idle"
        elif r["state"] == "idle" and not r["task"]:
            if r["dock"] and r["battery"] < CHARGE_UNTIL - 10:
                r["state"] = "charging"
            elif not r["dock"] and r["battery"] < CHARGE_AT:
                taken = {x["dock"] for x in self.robots if x["dock"]}
                free = [d for d in DOCKS if d["id"] not in taken]
                if free:
                    dock = min(free, key=lambda d: abs(d["dock"][0] - r["x"]) + abs(d["dock"][1] - r["y"]))
                    r.update(dock=dock["id"], state="moving", phase="to_dock",
                             path=route((r["x"], r["y"]), tuple(dock["dock"])))
        r["battery"] = max(0.0, r["battery"] - DRAIN[r["state"]] / r["health"] * dt / 60)

    def step(self) -> None:
        self.t += timedelta(seconds=DT)
        for _ in range(poisson(self.rate_per_min() * DT / 60, self.rng)):
            self.new_task()
        self.assign()
        for r in self.robots:
            self._robot_step(r)

    # ---- output ------------------------------------------------------------
    def snapshot(self) -> list[dict]:
        return [{"robot_id": r["id"], "timestamp": self.t, "state": r["state"], "x": round(r["x"], 2),
                 "y": round(r["y"], 2), "battery": round(r["battery"], 1), "task_id": r["task"],
                 "error_code": r["error_code"]} for r in self.robots]

    def queue_snapshot(self) -> dict:
        oldest = self.tasks[self.queue[0]]["created_at"] if self.queue else self.t
        row = {"timestamp": self.t, "queued": len(self.queue),
               "active": sum(1 for r in self.robots if r["task"]),
               "oldest_wait_s": (self.t - oldest).total_seconds(), "completed": self.completed}
        self.completed = 0
        return row

    def take_changed_tasks(self) -> list[dict]:
        rows = [self.tasks[t] for t in sorted(self.changed)]
        self.changed.clear()
        for tid in [t for t, task in self.tasks.items() if task["status"] == "done"]:
            del self.tasks[tid]  # finished tasks live on in the database only
        return rows

    def run(self, until: datetime, snapshot_every: int | None = 60) -> dict:
        """Advance to `until`. Snapshots every `snapshot_every` seconds, or only at the end if None."""
        telemetry, queue = [], []
        while self.t + timedelta(seconds=DT) <= until:
            self.step()
            if snapshot_every and int(self.t.timestamp()) % snapshot_every == 0:
                telemetry += self.snapshot()
                queue.append(self.queue_snapshot())
        if not snapshot_every:
            telemetry += self.snapshot()
            queue.append(self.queue_snapshot())
        return {"telemetry": telemetry, "queue": queue, "tasks": self.take_changed_tasks()}

    @classmethod
    def restore(cls, seed: int | None = None) -> "Fleet":
        """Rebuild a fleet from the latest telemetry and open tasks in the database."""
        latest = db.latest_by_robot()
        stamps = [r["timestamp"] for r in latest.values()]
        start = datetime.fromisoformat(max(stamps)) if stamps else datetime.now(timezone.utc)
        start = max(start, datetime.now(timezone.utc) - timedelta(hours=2))
        fleet = cls(start, seed if seed is not None else random.randrange(1 << 30), db.max_task_number())
        docks = {tuple(d["dock"]): d["id"] for d in DOCKS}
        for i, cfg in enumerate(ROBOTS):
            last = latest.get(cfg["id"])
            if not last:
                continue
            state = last["state"] if last["state"] in ("idle", "charging") else "idle"
            r = cls._robot(cfg, last["x"], last["y"], state, last["battery"])
            r["dock"] = docks.get((round(last["x"]), round(last["y"])))
            fleet.robots[i] = r
        for task in db.open_tasks():
            task = {**task, "created_at": datetime.fromisoformat(task["created_at"]), "robot_id": None,
                    "assigned_at": None, "status": "queued"}
            fleet.tasks[task["id"]] = task
            fleet.queue.append(task["id"])
            fleet.changed.add(task["id"])
        return fleet


def store(result: dict) -> int:
    db.upsert_tasks(result["tasks"])
    db.insert_queue(result["queue"])
    return db.insert_telemetry(result["telemetry"])


def start_fleet(hours: float = 24, seed: int = SEED) -> tuple[Fleet, int]:
    """Store `hours` of fleet history ending now; returns the running fleet and the telemetry rows stored."""
    end = datetime.now(timezone.utc).replace(second=0, microsecond=0)
    db.init_db()
    fleet = Fleet(end - timedelta(hours=hours), seed)
    return fleet, store(fleet.run(end))


def backfill(hours: float = 24, seed: int = SEED) -> int:
    """Store `hours` of fleet history ending now; returns the number of telemetry rows."""
    return start_fleet(hours, seed)[1]


def main() -> None:
    parser = argparse.ArgumentParser(description="Fill the database with simulated fleet history.")
    parser.add_argument("--hours", type=float, default=24)
    args = parser.parse_args()
    n = backfill(args.hours)
    print(f"stored {n} telemetry rows in {db.db_path()}")


if __name__ == "__main__":
    main()
