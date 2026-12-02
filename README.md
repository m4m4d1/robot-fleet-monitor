# Warehouse Robot Fleet Monitor

**Pemantau Armada Robot Gudang** for autonomous mobile robots (AMRs).

Monitors a fleet of 20 autonomous mobile robots in a fulfilment warehouse in Cikarang: where each
robot is on the floor plan, what it is doing (idle, moving, picking, charging, error), its battery,
current task and utilisation, and the task queue. It raises alerts for low batteries, robots in
error, robots stuck in traffic and a growing task backlog.

> Week 6 of Nusantara Intel: one new open-source
> information system for Indonesia every week, built in public one step per day.

## The warehouse

A fictional fulfilment centre, *PT Nusa Fulfilmen Cikarang*, in the Jababeka industrial estate.
The floor is 48 m x 30 m: 20 rack blocks between 11 vertical aisles, three cross-aisles, four pick
stations on the west wall and six charging docks on the north wall.

| Robots | Model | Speed | Payload |
|--------|-------|-------|---------|
| 15 | Kancil-L light tote AMR (fictional) | 1.2 m/s | 100 kg |
| 5 | Badak-H heavy shelf AMR (fictional) | 0.9 m/s | 600 kg |

## Alerts

| Alert | Default threshold |
|-------|-------------------|
| Low battery | below 20 % (high below 10 %) |
| Error state | any error code (obstacle, localisation lost, e-stop, bumper, drive motor) |
| Stuck | moving but not advancing for 3 minutes |
| Queue backlog | more than 30 tasks waiting, or the oldest waiting more than 10 minutes |

These are operating assumptions, not a standard: tune them for your own fleet.

## Roadmap this week

- [x] Mon: scaffold, floor plan, fleet and data model
- [x] Tue: fleet simulator and storage
- [x] Wed: REST API, utilisation and alerts
- [x] Thu: dashboard
- [ ] Fri: live floor plan and alerts panel
- [ ] Sat: Docker, tests and documentation
- [ ] Sun: live demo and v1.0 release

## License

MIT
