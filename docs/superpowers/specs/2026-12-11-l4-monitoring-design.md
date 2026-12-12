# L4 — Système de monitoring et d'alertes opérationnel (Design Doc)

**Date:** 2026-12-11
**Deliverable:** L4 (due semaine 9, migration phase)
**Approach:** A — Prometheus + Grafana + Alertmanager via Docker Compose
**Status:** Approved (approach A confirmed by user)

## Intent & Why

Provide real-time supervision of the event-custom-data-code mediator interop platform (DHIS2 ↔ SIGEC CRVS): availability, data volumes, error rates, and alerting on incidents. The contract (DOCUMENTATION TECHNIQUE §4.2 and the November monthly report) explicitly calls for Grafana/Prometheus dashboards (Infrastructure, OpenHIM, ETL) and Alertmanager rules for production.

## Goals

- Real-time dashboards: availability, volumes, error rates across Infrastructure, OpenHIM, and ETL layers
- Alerting on critical incidents: mediator down, OpenHIM down, sync failure, high error rate, low daily volume
- Notifications via email using SMTP already configured in `.env`
- Run alongside the existing `docker-compose.yml` without disrupting the mediator or OpenHIM
- Reuse existing `/health` and `/version` endpoints and the `sync_log.db` run statistics

## Non-Goals

- Replacing OpenHIM's built-in channel alerts (those remain)
- Long-term metrics retention beyond Prometheus default (15 days)
- Pushing metrics to an external SaaS

## Constraints

- Stack already uses Docker Compose on `openhim-network` external network
- Mediator is a Python HTTP service on port 3005 (`http_mediator.py`)
- `sync_log.db` (SQLite) holds per-run stats (fetched/transformed/synced/skipped/failed)
- OpenHIM `/heartbeat` on port 8080 (separate OpenHIM install, reachable at 165.211.23.6:8080)
- `.env` has `SMTP_USER`/`SMTP_PASS`/`EMAIL_FROM` for alert email
- No new Python dependencies beyond the standard library (avoid rebuilding the image for a pip package)

## Components

### 1. `docker-compose.monitoring.yml` (new file)

Services on `openhim-network`:
- **prometheus** (`prom/prometheus:v2.47.0`) — scrapes mediator `/metrics`, OpenHIM `/heartbeat`, and its own metrics; 15-day retention
- **grafana** (`grafana/grafana:10.2.0`) — dashboards provisioned via JSON files, default admin credentials
- **alertmanager** (`prom/alertmanager:v0.26.0`) — email notifications via SMTP from `.env`

### 2. Mediator `/metrics` endpoint (new code in `adapters/http_adapter.py`)

Prometheus text-format metrics at `GET /metrics`:
- `mediator_up` (1/0) — health status from `/health`
- `mediator_version_info` — version/build info as label
- `sync_events_fetched_total`, `sync_events_transformed_total`, `sync_events_synced_total`, `sync_events_skipped_total`, `sync_events_failed_total` — counters from latest run in `sync_log.db`
- `sync_last_run_timestamp` — last run unix timestamp
- `mediator_uptime_seconds` — process uptime

Reads `sync_log.db` via existing `core.sync_log` / `core.audit` patterns.

### 3. `prometheus.yml` (scrape config)

Scrape targets:
- mediator:3005/metrics (every 30s)
- openhim-core:8080/heartbeat (every 30s) — via OpenHIM container on the network
- prometheus itself (every 30s)

### 4. Alertmanager rules (`alerts.yml`)

- `MediatorDown` — `mediator_up == 0` for 2m → critical, email
- `OpenHIMDown` — OpenHIM heartbeat failing for 2m → critical, email
- `SyncFailed` — last run had `failed > 0` or no run in 26h → warning, email
- `HighErrorRate` — `failed / fetched > 5%` on last run → warning, email
- `LowDailyVolume` — `synced == 0` on last run → warning, email

### 5. Grafana dashboards (provisioned, JSON)

- **Infrastructure**: container uptime, restarts, disk, memory
- **OpenHIM**: heartbeat status, channel health
- **ETL**: events fetched/synced/failed per run, last-run timestamp

### 6. Deployment

`docker compose -f docker-compose.yml -f docker-compose.monitoring.yml up -d`

## What's Left to the Builder

- Exact Grafana dashboard panel queries (PromQL) — reasonable defaults acceptable
- SMTP alert routing details (from/to addresses) — pull from existing `.env` vars
- Whether to bind Grafana/Prometheus ports to host or keep internal to `openhim-network`
- Test plan: verify `/metrics` returns valid Prometheus text format, dashboards load, alert email fires

## Approaches Considered

| Approach | Why not selected |
|----------|-----------------|
| B — Custom shell scripts only | No dashboards; contract requires Grafana |
| C — Prometheus + Grafana, scripted alerts | Grafana alerting needs Alertmanager anyway; A is complete |
| A — Full Prometheus + Grafana + Alertmanager | **Selected** — matches contract, self-contained in Docker |
