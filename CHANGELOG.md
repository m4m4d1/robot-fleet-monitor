# Changelog

## 1.0.0

First release.

- Live demo on GitHub Pages, built from a static snapshot of the API (`python -m app.export_demo`).
- Dockerfile, tests for the telemetry ingest endpoint and API key, and full documentation.
- Live floor plan with robot positions coloured by state and a 24-hour alerts panel linked to the robot detail.
- Bilingual (EN/ID) dashboard: summary, robot table, robot detail with battery chart coloured by state, task queue and
  throughput chart.
- REST API: robots, history, task queue, throughput, summary, alerts and a telemetry ingest endpoint (`/docs` for details).
- Utilisation, stuck detection and alert episodes for low battery, errors, stuck robots and queue backlog.
- Fleet simulator with a warehouse day, task assignment, battery drain and charging, traffic jams and errors, and SQLite storage
  (`python -m app.simulator --hours 24`).
- Project scaffold, the warehouse floor plan (racks, aisles, pick stations, charging docks), 20 robots, alert thresholds and the telemetry data model.
