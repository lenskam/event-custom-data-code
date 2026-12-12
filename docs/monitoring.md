# Monitoring & Alerting (L4)

## Overview

The monitoring stack provides real-time supervision of the `event-custom-data-code` mediator interop platform (DHIS2 ↔ SIGEC CRVS). It covers three layers:

| Layer | Tool | What it monitors |
|-------|------|------------------|
| Infrastructure | Node Exporter, cAdvisor, Prometheus | Host CPU/memory/disk, container health, DB size |
| OpenHIM | Blackbox Exporter | `/heartbeat` endpoint uptime and latency |
| ETL (business) | Mediator `/metrics` endpoint | Sync runs, event volumes, error rates, daily volume |

Alerts are delivered via email through Alertmanager (SMTP, Gmail). Grafana dashboards provide visual supervision of availability, volumes, and error rates.

This deliverable corresponds to **L4 — Système de monitoring et d'alertes opérationnel**, due **semaine 9** of the migration phase.

---

## Components

```
┌─────────────────────────────────────────────────────────────────┐
│                      MONITORING STACK (L4)                      │
├─────────────────────────────────────────────────────────────────┤
│                                                                 │
│  ┌──────────────┐     ┌──────────────┐     ┌──────────────┐   │
│  │   Prometheus │────▶│   Grafana    │────▶│  Dashboards  │   │
│  │   (scrape)   │     │   (visual)   │     │ Infra/OpenHIM│   │
│  └──────┬───────┘     └──────┬───────┘     │    ETL       │   │
│         │                    │             └──────────────┘   │
│  ┌──────▼───────┐     ┌──────▼───────┐                         │
│  │   Alertmanager│────▶│   Email      │                         │
│  │   (alerts)    │     │   (SMTP)     │                         │
│  └──────┬───────┘     └──────────────┘                         │
│         │                                                        │
│  ┌──────▼───────┐     ┌──────────────┐     ┌──────────────┐   │
│  │  Blackbox    │────▶│ OpenHIM      │────▶│  /heartbeat  │   │
│  │  Exporter    │     │  probe       │     │  (port 8080) │   │
│  └──────────────┘     └──────────────┘     └──────────────┘   │
│                                                                 │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │  Mediator (port 3005) → GET /metrics                     │  │
│  │  Prometheus text-format metrics from sync_log.db         │  │
│  └──────────────────────────────────────────────────────────┘  │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

All services attach to the existing external Docker network `openhim-network`, so Prometheus can scrape the mediator at `event-custom-data-code:3005/metrics`.

---

## Files

| File | Purpose |
|------|---------|
| `docker-compose.monitoring.yml` | Monitoring compose stack (Prometheus, Grafana, Alertmanager, Blackbox, Node Exporter, cAdvisor) |
| `monitoring/prometheus/prometheus.yml` | Prometheus scrape configuration |
| `monitoring/prometheus/rules/alerts.yml` | Prometheus alerting rules (infra + ETL) |
| `monitoring/alertmanager/alertmanager.yml` | Alertmanager email notification config |
| `monitoring/blackbox/blackbox.yml` | Blackbox Exporter probe modules |
| `monitoring/grafana/provisioning/datasources/datasource.yml` | Grafana Prometheus datasource provisioning |
| `monitoring/grafana/provisioning/dashboards/dashboards.yml` | Grafana dashboard provisioning |
| `monitoring/grafana/provisioning/dashboards/dashboard-infrastructure.json` | Infrastructure dashboard (CPU, memory, disk, container health) |
| `monitoring/grafana/provisioning/dashboards/dashboard-openhim.json` | OpenHIM dashboard (heartbeat, latency, error rate, throughput) |
| `monitoring/grafana/provisioning/dashboards/dashboard-etl.json` | ETL dashboard (sync runs, events, duration, daily volume) |

---

## Mediator `/metrics` Endpoint

The HTTP adapter (`adapters/http_adapter.py`) exposes `GET /metrics` on port 3005, returning Prometheus text exposition format. It reads statistics from `sync_log.db` (SQLite) — the same database used by `run_daily.sh` for daily batch exports.

### Metrics emitted

| Metric | Type | Labels | Description |
|--------|------|--------|-------------|
| `mediator_up` | gauge | — | Mediator is operational (always `1`) |
| `mediator_uptime_seconds` | counter | — | Process uptime since server start |
| `db_size_bytes` | gauge | — | Size of `sync_log.db` in bytes |
| `sync_runs_total` | counter | `status="completed\|failed"` | Total runs aggregated by status |
| `sync_events_fetched_total` | counter | — | Events fetched in last completed run |
| `sync_events_transformed_total` | counter | — | Events transformed in last completed run |
| `sync_events_sent_total` | counter | — | Events sent/synced in last completed run |
| `sync_events_skipped_total` | counter | — | Events skipped in last completed run |
| `sync_events_errors_total` | counter | — | Events in error in last completed run |
| `sync_last_run_timestamp` | gauge | — | Unix timestamp of last completed run |
| `sync_duration_seconds` | gauge | — | Duration of last completed run (seconds) |

When no runs exist yet, all `sync_events_*_total` counters are emitted as `0` so Prometheus always sees the metric family.

### Example output

```
# HELP mediator_up Whether the mediator is operational
# TYPE mediator_up gauge
mediator_up 1
# HELP mediator_uptime_seconds Mediator process uptime in seconds
# TYPE mediator_uptime_seconds counter
mediator_uptime_seconds 3600.500
# HELP db_size_bytes Size of sync_log.db in bytes
# TYPE db_size_bytes gauge
db_size_bytes 49152
# HELP sync_runs_total Total runs by status
# TYPE sync_runs_total counter
sync_runs_total{status="completed"} 5
sync_runs_total{status="failed"} 1
# HELP sync_events_fetched_total Events in last completed run
# TYPE sync_events_fetched_total counter
sync_events_fetched_total 100
# HELP sync_events_transformed_total Events in last completed run
# TYPE sync_events_transformed_total counter
sync_events_transformed_total 95
# HELP sync_events_sent_total Events in last completed run
# TYPE sync_events_sent_total counter
sync_events_sent_total 90
# HELP sync_events_skipped_total Events in last completed run
# TYPE sync_events_skipped_total counter
sync_events_skipped_total 5
# HELP sync_events_errors_total Events in last completed run
# TYPE sync_events_errors_total counter
sync_events_errors_total 0
# HELP sync_last_run_timestamp Unix timestamp of last completed run
# TYPE sync_last_run_timestamp gauge
sync_last_run_timestamp 1733952000
# HELP sync_duration_seconds Duration of last completed run in seconds
# TYPE sync_duration_seconds gauge
sync_duration_seconds 1.500
```

### Error handling

If `sync_log.db` is missing or unreadable, the endpoint returns `500` with:
```
# ERROR metrics generation failed
```

---

## Alert Rules

Alerts are defined in `monitoring/prometheus/rules/alerts.yml`, evaluated every 15 seconds, and routed to Alertmanager for email delivery.

### Infrastructure alerts

| Alert | Expression | For | Severity | Description |
|-------|-----------|-----|----------|-------------|
| `MediatorDown` | `up{job="mediator"} == 0` | 2m | critical | Mediator has not responded to scrapes for more than 2 minutes |
| `OpenHIMDown` | `probe_success{job="openhim-blackbox"} == 0` | 2m | critical | OpenHIM `/heartbeat` probe has failed for more than 2 minutes |

### ETL alerts

| Alert | Expression | For | Severity | Description |
|-------|-----------|-----|----------|-------------|
| `SyncFailed` | `increase(sync_runs_total{status="failed"}[15m]) > 0` | 1m | critical | A sync run failed within the last 15 minutes |
| `HighErrorRate` | `rate(sync_events_errors_total[5m]) / rate(sync_events_fetched_total[5m]) > 0.1` | 5m | warning | More than 10% of fetched events resulted in errors over 5 minutes |
| `LowDailyVolume` | `increase(sync_events_fetched_total[24h]) < 10` | 0m | warning | Fewer than 10 events fetched in the last 24 hours |

All alerts carry labels `service=event-custom-data-code` and `domain=infra\|etl`.

---

## Grafana Dashboards

Three dashboards are provisioned via JSON files under `monitoring/grafana/provisioning/dashboards/`:

| Dashboard | Panels | Focus |
|-----------|--------|-------|
| **Infrastructure** | Mediator uptime, DB size, container CPU, container memory, host disk usage, host memory usage, HTTP request rate | Host and container health |
| **OpenHIM** | OpenHIM heartbeat (up/down), probe latency, mediator response latency (p50/p95/p99), mediator error rate (5xx), request volume by endpoint, channel throughput | Integration layer health |
| **ETL** | Sync runs timeline (completed/failed), events fetched vs sent, errors and skipped, last run duration, last run timestamp, daily volume trend (24h), error rate (5m), duplicate rate | Business KPIs for the sync pipeline |

Dashboards auto-reload every 30 seconds via Grafana file provisioning (`dashboards.yml`).

---

## Alertmanager Configuration

Alertmanager sends email notifications via SMTP (Gmail). Configuration is in `monitoring/alertmanager/alertmanager.yml`. Variables `${ALERT_EMAIL}` and `${ALERT_EMAIL_PASSWORD}` are substituted at deploy time via `envsubst` from the `.env` file.

| Setting | Source |
|---------|--------|
| SMTP smarthost | `smtp.gmail.com:587` |
| `smtp_from` | `${ALERT_EMAIL}` |
| `smtp_auth_username` | `${ALERT_EMAIL}` |
| `smtp_auth_password` | `${ALERT_EMAIL_PASSWORD}` |
| `smtp_require_tls` | `true` |
| Receiver `ops-email` | `${ALERT_EMAIL}` |

Routing:
- `group_by`: `alertname`, `severity`, `domain`
- `group_wait`: 30s
- `group_interval`: 5m
- `repeat_interval`: 4h

---

## Environment Variables

Add these to `.env` (template in `.env.example`):

| Variable | Default | Description |
|----------|---------|-------------|
| `ALERT_EMAIL` | (required) | Email address for alert notifications |
| `ALERT_EMAIL_PASSWORD` | (required) | Gmail App Password for SMTP auth |
| `PROMETHEUS_PORT` | `9090` | Prometheus web UI port |
| `ALERTMANAGER_PORT` | `9093` | Alertmanager web UI port |
| `GRAFANA_PORT` | `3000` | Grafana web UI port |
| `BLACKBOX_PORT` | `9115` | Blackbox Exporter port |
| `NODE_EXPORTER_PORT` | `9100` | Node Exporter port |
| `CADVISOR_PORT` | `8080` | cAdvisor port |
| `GF_SECURITY_ADMIN_PASSWORD` | `admin` | Grafana admin password |
| `MONITORING_HOST` | `localhost` | Grafana server root URL host |

---

## Deployment

### Local development

```bash
# From the project root
docker compose -f docker-compose.yml -f docker-compose.monitoring.yml up -d
```

This brings up both the mediator and the full monitoring stack on the `openhim-network`.

### Production (remote VPS)

The monitoring stack mirrors the remote deployment at `/home/minsantebunec/monitoring/deploy/`:

```bash
# On the remote server
cd /home/minsantebunec/monitoring/deploy
./deploy-monitoring.sh
```

The deploy script:
1. Creates the `monitoring-net` Docker network
2. Runs `envsubst` on `alertmanager.yml` to substitute SMTP variables
3. Runs `docker compose up -d` from inside `monitoring/`

Access URLs (after deploy):
- Prometheus: `http://<host>:9092` (port from remote `.env`)
- Grafana: `http://<host>:3001`
- Alertmanager: `http://<host>:9094`

### Verification

```bash
# Check mediator /metrics endpoint
curl -s http://event-custom-data-code:3005/metrics

# Check Prometheus is healthy
curl -s http://localhost:9090/-/healthy

# Check Grafana is healthy
curl -s http://localhost:3000/api/health

# Check Alertmanager is healthy
curl -s http://localhost:9093/-/healthy

# Run the monitoring healthcheck script
./healthcheck-monitoring.sh
```

---

## Integration with Existing Monitoring

The remote server already runs an OpenHIM watchdog (`watchdog_openhim.sh`, cron `*/5 * * * *`) that checks `/heartbeat` on port 8080 and auto-restarts `openhim-core`. The new monitoring stack complements this with:

- **Prometheus scraping** of the mediator `/metrics` endpoint (sync statistics, not just uptime)
- **Grafana dashboards** for visual supervision (the watchdog has no dashboard)
- **Alertmanager email rules** for ETL-specific conditions (sync failures, error rates, low volume)
- **Historical metrics** (15-day retention in Prometheus TSDB)

The existing `backup_mongo.sh` (cron `0 2 * * *`, 7-day retention) continues to run independently for OpenHIM MongoDB backups.

---

## Testing

The `/metrics` endpoint is covered by 3 tests in `tests/test_http_adapter.py::TestMetricsEndpoint`:

- `test_metrics_endpoint_returns_prometheus_text_format` — verifies 200, `text/plain` content type, and presence of core metrics (`mediator_up`, `mediator_uptime_seconds`, `sync_events_*_total`, `db_size_bytes`)
- `test_metrics_endpoint_reflects_db_runs` — verifies metrics reflect `sync_log.db` run data (completed/failed counts, fetched/errors totals, timestamp, duration)
- `test_metrics_endpoint_500_when_db_path_invalid` — verifies 500 error when DB path is unreadable

Run with:
```bash
python -m pytest tests/test_http_adapter.py::TestMetricsEndpoint -v
```

All 54 tests in `tests/test_http_adapter.py` pass.
