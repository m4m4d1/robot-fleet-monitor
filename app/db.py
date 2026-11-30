"""SQLite storage for telemetry, tasks and queue snapshots (standard library only)."""
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import config

TELEMETRY_COLUMNS = ["robot_id", "timestamp", "state", "x", "y", "battery", "task_id", "error_code"]
TASK_COLUMNS = ["id", "kind", "created_at", "source", "dest", "robot_id", "assigned_at", "completed_at", "status"]
QUEUE_COLUMNS = ["timestamp", "queued", "active", "oldest_wait_s", "completed"]
TIME_COLUMNS = {"timestamp", "created_at", "assigned_at", "completed_at"}

SCHEMA = """
CREATE TABLE IF NOT EXISTS telemetry (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    robot_id TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    state TEXT NOT NULL,
    x REAL, y REAL, battery REAL,
    task_id TEXT,
    error_code TEXT
);
CREATE INDEX IF NOT EXISTS idx_telemetry_robot_time ON telemetry (robot_id, timestamp);
CREATE INDEX IF NOT EXISTS idx_telemetry_time ON telemetry (timestamp);
CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    kind TEXT NOT NULL,
    created_at TEXT NOT NULL,
    source TEXT NOT NULL,
    dest TEXT NOT NULL,
    robot_id TEXT,
    assigned_at TEXT,
    completed_at TEXT,
    status TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks (status);
CREATE INDEX IF NOT EXISTS idx_tasks_completed ON tasks (completed_at);
CREATE TABLE IF NOT EXISTS queue (
    timestamp TEXT PRIMARY KEY,
    queued INTEGER NOT NULL,
    active INTEGER NOT NULL,
    oldest_wait_s REAL NOT NULL,
    completed INTEGER NOT NULL
);
"""


def db_path() -> Path:
    return config.DB_PATH


@contextmanager
def connect():
    path = db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()


def init_db() -> None:
    with connect() as conn:
        conn.executescript(SCHEMA)


def to_iso(ts: datetime | str | None) -> str | None:
    if ts is None or isinstance(ts, str):
        return ts
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts.astimezone(timezone.utc).isoformat(timespec="seconds")


def since(hours: float) -> str:
    return to_iso(datetime.now(timezone.utc) - timedelta(hours=hours))


def _write(table: str, columns: list[str], rows: list[dict], verb: str = "INSERT") -> int:
    data = [tuple(to_iso(r.get(c)) if c in TIME_COLUMNS else r.get(c) for c in columns) for r in rows]
    with connect() as conn:
        conn.executemany(
            f"{verb} INTO {table} ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})", data)
    return len(data)


def insert_telemetry(rows: list[dict]) -> int:
    return _write("telemetry", TELEMETRY_COLUMNS, rows)


def upsert_tasks(rows: list[dict]) -> int:
    return _write("tasks", TASK_COLUMNS, rows, "INSERT OR REPLACE")


def insert_queue(rows: list[dict]) -> int:
    return _write("queue", QUEUE_COLUMNS, rows, "INSERT OR REPLACE")


def count() -> int:
    """Number of telemetry rows."""
    with connect() as conn:
        return conn.execute("SELECT COUNT(*) FROM telemetry").fetchone()[0]


def latest_by_robot() -> dict[str, dict]:
    sql = """
        SELECT t.* FROM telemetry t
        JOIN (SELECT robot_id, MAX(timestamp) AS ts FROM telemetry GROUP BY robot_id) m
          ON t.robot_id = m.robot_id AND t.timestamp = m.ts
    """
    out: dict[str, dict] = {}
    with connect() as conn:
        for row in conn.execute(sql + " ORDER BY t.id"):
            out[row["robot_id"]] = dict(row)  # last row wins if two share a timestamp
    return out


def history(robot_id: str | None = None, hours: float = 24) -> list[dict]:
    sql = "SELECT * FROM telemetry WHERE timestamp >= ?"
    args: list = [since(hours)]
    if robot_id:
        sql += " AND robot_id = ?"
        args.append(robot_id)
    with connect() as conn:
        return [dict(r) for r in conn.execute(sql + " ORDER BY timestamp, id", args)]


def tasks(status: str | None = None, limit: int = 200) -> list[dict]:
    sql = "SELECT * FROM tasks"
    args: list = []
    if status:
        sql += " WHERE status = ?"
        args.append(status)
    order = "completed_at DESC" if status == "done" else "created_at"
    with connect() as conn:
        return [dict(r) for r in conn.execute(f"{sql} ORDER BY {order} LIMIT ?", args + [limit])]


def open_tasks() -> list[dict]:
    """Tasks waiting for a robot or being carried out, oldest first."""
    with connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM tasks WHERE status IN ('queued', 'active') ORDER BY created_at")]


def tasks_done_since(hours: float) -> list[dict]:
    with connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM tasks WHERE status = 'done' AND completed_at >= ? ORDER BY completed_at", (since(hours),))]


def max_task_number() -> int:
    with connect() as conn:
        row = conn.execute("SELECT MAX(CAST(SUBSTR(id, 2) AS INTEGER)) FROM tasks WHERE id LIKE 'T%'").fetchone()
        return row[0] or 0


def queue_history(hours: float = 24) -> list[dict]:
    with connect() as conn:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM queue WHERE timestamp >= ? ORDER BY timestamp", (since(hours),))]


def prune(keep_hours: float) -> None:
    """Drop telemetry and queue snapshots older than `keep_hours`."""
    cutoff = since(keep_hours)
    with connect() as conn:
        conn.execute("DELETE FROM telemetry WHERE timestamp < ?", (cutoff,))
        conn.execute("DELETE FROM queue WHERE timestamp < ?", (cutoff,))
