# Warehouse Robot Fleet Monitor

**Pemantau Armada Robot Gudang** for autonomous mobile robots (AMRs).

Monitors a fleet of 20 autonomous mobile robots in a fulfilment warehouse in Cikarang: where each
robot is on the floor plan, what it is doing (idle, moving, picking, charging, error), its battery,
current task and utilisation, and the task queue. It raises alerts for low batteries, robots in
error, robots stuck in traffic and a growing task backlog.

> Week 6 of Nusantara Intel: one new open-source
> information system for Indonesia every week, built in public one step per day.

**Live demo:** https://m4m4d1.github.io/robot-fleet-monitor/ (simulated data)

## Features

- **Live floor plan** of a 48 m x 30 m warehouse: racks, aisles, pick stations, charging docks and
  every robot coloured by state, with the destination of the selected robot's task.
- **Robot status**: state, position, battery, current task, tasks done and utilisation (share of
  time moving or picking) over the last 24 hours.
- **Task queue**: tasks waiting for a robot and in progress, with how long each has waited, and
  throughput and queue length per 15 minutes.
- **Alerts** as episodes with a start and an end: low battery, robot error (with its error code),
  robot stuck, and queue backlog.
- **Bilingual dashboard** (English / Bahasa Indonesia), refreshed every 15 seconds.
- **REST API** with interactive docs at `/docs`, including an endpoint for robot telemetry.
- **Simulator** with a realistic warehouse day (morning and evening peaks), nearest-robot task
  assignment, battery drain and charging, traffic jams and errors, so the system runs out of the
  box.

## Run it

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn app.main:app --reload
```

Open http://localhost:8000 for the dashboard and http://localhost:8000/docs for the API.
On first start the database is filled with 24 hours of simulated fleet history; after that the
simulator moves the fleet forward every 15 seconds.

With Docker:

```bash
docker build -t robot-fleet-monitor .
docker run -p 8000:8000 -v rf-data:/data robot-fleet-monitor
```

## Configuration

| Variable | Default | Meaning |
|----------|---------|---------|
| `RF_DB` | `data/fleet.db` | SQLite database file |
| `RF_SIMULATE` | `1` | `0` turns the simulator off (use with a real fleet manager) |
| `RF_SIM_INTERVAL` | `15` | Seconds between simulator updates |
| `RF_KEEP_HOURS` | `168` | Telemetry older than this is deleted |
| `RF_API_KEY` | not set | If set, `POST /api/telemetry` needs the header `X-API-Key` |
| `RF_LOW_BATTERY` | `20` | Low-battery alert, % |
| `RF_STUCK_MINUTES` | `3` | Minutes "moving" without advancing before a robot counts as stuck |
| `RF_QUEUE_LIMIT` | `30` | Tasks waiting before a backlog alert |
| `RF_QUEUE_WAIT` | `10` | Minutes the oldest task may wait before a backlog alert |

The floor plan, robots and models live in `app/config.py`.

## API

| Method | Path | Returns |
|--------|------|---------|
| GET | `/api/robots?hours=24` | Every robot with latest telemetry, flags, utilisation and tasks done |
| GET | `/api/robots/{id}` | One robot with its current task |
| GET | `/api/robots/{id}/history?hours=24&every=5` | Telemetry history, one point every `every` minutes |
| GET | `/api/tasks?status=open` | Task queue (`open`, `queued`, `active` or `done`) |
| GET | `/api/queue/history?hours=24&bucket=15` | Tasks done, queue length and longest wait per bucket |
| GET | `/api/summary` | Robots per state, utilisation, throughput, queue and alert counts |
| GET | `/api/alerts?hours=24` | Low battery, error, stuck and backlog episodes |
| GET | `/api/meta` | Floor plan, robots, states, error codes and thresholds |
| POST | `/api/telemetry` | Store a robot status report; returns the robot's flags |

Send a status report from a robot or the fleet manager:

```bash
curl -X POST http://localhost:8000/api/telemetry \
  -H "Content-Type: application/json" \
  -d '{"robot_id": "AMR-07", "state": "error", "error_code": "E-LOC", "x": 22.0, "y": 15.0, "battery": 41.5}'
```

## How the fleet is assessed

| Measure | Rule |
|---------|------|
| Utilisation | share of snapshots in which the robot is moving or picking |
| Low battery | below 20 % while not charging; high severity below 10 % |
| Error | robot reports state `error` with a code: E-OBST obstacle, E-LOC localisation lost, E-ESTOP emergency stop, E-BUMP bumper, E-DRV drive motor |
| Stuck | reports `moving` but stays within 0.3 m for 3 minutes or more |
| Backlog | more than 30 tasks waiting, or the oldest waiting more than 10 minutes |

Robots go to a free dock below 25 % and charge to 95 %. During a backlog the simulated fleet
manager lets robots keep working down to 15 %, which is a common trade-off and the usual cause of
low-battery alerts. These thresholds are operating assumptions based on common lithium AMR
practice, not a standard: tune them for your own robots.

## Tests

```bash
pytest -q
```

## Notes

The warehouse, company and robot models are fictional and every number is simulated; Jababeka,
Cikarang is a real industrial estate. Check your robot vendor's battery and safety guidance before
using these thresholds for real operations.

## Built this week

- [x] Mon: scaffold, floor plan, fleet and data model
- [x] Tue: fleet simulator and storage
- [x] Wed: REST API, utilisation and alerts
- [x] Thu: dashboard
- [x] Fri: live floor plan and alerts panel
- [x] Sat: Docker, tests and documentation
- [x] Sun: live demo and v1.0 release

## License

MIT
