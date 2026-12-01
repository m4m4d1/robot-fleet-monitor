"""REST API (and, once the web/ folder exists, the dashboard).

    uvicorn app.main:app --reload      # then open http://localhost:8000 and /docs

Environment variables:
    RF_DB             SQLite file (default data/fleet.db)
    RF_SIMULATE       1 (default) to run the fleet simulator, advanced every RF_SIM_INTERVAL seconds
    RF_SIM_INTERVAL   seconds between simulator updates (default 15)
    RF_KEEP_HOURS     telemetry older than this is deleted (default 168)
    RF_API_KEY        if set, POST /api/telemetry requires the header X-API-Key
    RF_LOW_BATTERY, RF_STUCK_MINUTES, RF_QUEUE_LIMIT, RF_QUEUE_WAIT   alert thresholds
"""
import asyncio
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.staticfiles import StaticFiles

from . import __version__, config, db, fleet, simulator
from .config import ROBOT_IDS, ROBOTS
from .models import TelemetryIn

WEB_DIR = Path(__file__).resolve().parent.parent / "web"


async def simulate_forever(sim: simulator.Fleet, interval: int, keep_hours: float) -> None:
    while True:
        await asyncio.sleep(interval)
        simulator.store(sim.run(datetime.now(timezone.utc), snapshot_every=None))
        db.prune(keep_hours)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    task = None
    if os.environ.get("RF_SIMULATE", "1") == "1":
        sim = simulator.start_fleet(hours=24)[0] if db.count() == 0 else simulator.Fleet.restore()
        task = asyncio.create_task(simulate_forever(sim, int(os.environ.get("RF_SIM_INTERVAL", "15")),
                                                    float(os.environ.get("RF_KEEP_HOURS", "168"))))
    yield
    if task:
        task.cancel()


app = FastAPI(
    title="Warehouse Robot Fleet Monitor",
    description="Autonomous mobile robots in a warehouse: position, state, battery, tasks, utilisation and alerts.",
    version=__version__,
    lifespan=lifespan,
)


def now() -> datetime:
    return datetime.now(timezone.utc)


def check_robot(robot_id: str) -> dict:
    if robot_id not in ROBOT_IDS:
        raise HTTPException(404, f"unknown robot '{robot_id}'")
    return next(r for r in ROBOTS if r["id"] == robot_id)


def done_counts(hours: float) -> dict[str, int]:
    out: dict[str, int] = {}
    for t in db.tasks_done_since(hours):
        out[t["robot_id"]] = out.get(t["robot_id"], 0) + 1
    return out


def robot_views(hours: float = 24) -> list[dict]:
    latest = db.latest_by_robot()
    snaps: dict[str, list[dict]] = {}
    for s in db.history(hours=hours):
        snaps.setdefault(s["robot_id"], []).append(s)
    done = done_counts(hours)
    return [fleet.robot_view(r, latest.get(r["id"]), snaps.get(r["id"], []), done.get(r["id"], 0)) for r in ROBOTS]


@app.get("/api/health")
def health() -> dict:
    return {"status": "ok", "version": __version__, "robots": len(ROBOTS), "telemetry": db.count(),
            "open_tasks": len(db.open_tasks())}


@app.get("/api/meta")
def meta() -> dict:
    """Floor plan, robots, states, error codes and thresholds, for building a UI."""
    return {
        "site": config.SITE, "floor": config.FLOOR, "aisles_x": config.AISLES_X,
        "cross_aisles_y": config.CROSS_AISLES_Y, "highway_x": config.HIGHWAY_X, "racks": config.RACKS,
        "stations": config.STATIONS, "docks": config.DOCKS, "models": config.MODELS, "robots": ROBOTS,
        "states": config.STATES, "error_codes": config.ERROR_CODES, "task_kinds": config.TASK_KINDS,
        "thresholds": {"low_battery": config.LOW_BATTERY, "critical_battery": config.CRITICAL_BATTERY,
                       "charge_at": config.CHARGE_AT, "stuck_minutes": config.STUCK_MINUTES,
                       "queue_limit": config.QUEUE_LIMIT, "queue_wait_minutes": config.QUEUE_WAIT_MINUTES},
    }


@app.get("/api/robots")
def robots(hours: float = Query(24, gt=0, le=24 * 7)) -> list[dict]:
    """Every robot with its latest telemetry, utilisation and tasks done over the last `hours`."""
    return robot_views(hours)


@app.get("/api/robots/{robot_id}")
def robot(robot_id: str, hours: float = Query(24, gt=0, le=24 * 7)) -> dict:
    cfg = check_robot(robot_id)
    snaps = db.history(robot_id, hours)
    view = fleet.robot_view(cfg, db.latest_by_robot().get(robot_id), snaps, done_counts(hours).get(robot_id, 0))
    task = next((t for t in db.open_tasks() if t["robot_id"] == robot_id), None)
    return {**view, "task": fleet.task_view(task, now()) if task else None}


@app.get("/api/robots/{robot_id}/history")
def robot_history(robot_id: str, hours: float = Query(24, gt=0, le=24 * 7),
                  every: int = Query(5, ge=1, le=60, description="minutes between returned points")) -> list[dict]:
    check_robot(robot_id)
    out, last = [], None
    for s in db.history(robot_id, hours):
        t = fleet.ts(s["timestamp"])
        if last is None or (t - last).total_seconds() >= every * 60 - 1:
            out.append(s)
            last = t
    return out


@app.get("/api/tasks")
def tasks(status: str = Query("open", pattern="^(open|queued|active|done)$"),
          limit: int = Query(100, ge=1, le=1000)) -> list[dict]:
    """The task queue (open = waiting or in progress, oldest first) or recently finished tasks."""
    rows = db.open_tasks()[:limit] if status == "open" else db.tasks(status, limit)
    return [fleet.task_view(t, now()) for t in rows]


@app.get("/api/queue/history")
def queue_history(hours: float = Query(24, gt=0, le=24 * 7), bucket: int = Query(15, ge=1, le=120)) -> list[dict]:
    return fleet.throughput(db.queue_history(hours), bucket)


@app.get("/api/summary")
def summary() -> dict:
    views = robot_views(24)
    counts = {k: 0 for k in config.STATES}
    for v in views:
        if v["state"]:
            counts[v["state"]] += 1
    queue = db.queue_history(1)
    last = queue[-1] if queue else None
    util = [v["utilisation"] for v in views if v["utilisation"] is not None]
    batteries = [v["latest"]["battery"] for v in views if v["latest"]]
    found = fleet.alerts(db.history(hours=24), db.queue_history(24))
    return {
        "robots": len(ROBOTS),
        "reporting": sum(1 for v in views if v["latest"]),
        "state_counts": counts,
        "working": counts["moving"] + counts["picking"],
        "utilisation_24h": round(sum(util) / len(util), 1) if util else None,
        "average_battery": round(sum(batteries) / len(batteries), 1) if batteries else None,
        "tasks_done_1h": sum(q["completed"] for q in queue),
        "tasks_done_24h": len(db.tasks_done_since(24)),
        "queued": last["queued"] if last else 0,
        "oldest_wait_minutes": round(last["oldest_wait_s"] / 60, 1) if last else 0,
        "flagged_robots": sum(1 for v in views if v["flags"]),
        "alerts_active": sum(1 for a in found if a["active"]),
        "alerts_24h": len(found),
    }


@app.get("/api/alerts")
def alerts(hours: float = Query(24, gt=0, le=24 * 7)) -> list[dict]:
    return fleet.alerts(db.history(hours=hours), db.queue_history(hours))[:200]


@app.post("/api/telemetry", status_code=201)
def ingest(report: TelemetryIn, x_api_key: str | None = Header(None)) -> dict:
    """Store a status report from a robot or the fleet manager and return the robot's flags."""
    key = os.environ.get("RF_API_KEY")
    if key and x_api_key != key:
        raise HTTPException(401, "invalid or missing X-API-Key")
    row = report.model_dump()
    row["timestamp"] = row["timestamp"] or now()
    db.insert_telemetry([row])
    cfg = check_robot(report.robot_id)
    snaps = db.history(report.robot_id, 1)
    return fleet.robot_view(cfg, db.latest_by_robot().get(report.robot_id), snaps, 0)


if WEB_DIR.exists():
    app.mount("/", StaticFiles(directory=WEB_DIR, html=True), name="web")
