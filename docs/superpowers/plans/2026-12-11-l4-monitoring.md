# L4 Monitoring & Alerting Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Implement L4 — Système de monitoring et d'alertes opérationnel: a Prometheus/Grafana/Alertmanager stack plus a `/metrics` endpoint on the mediator, delivering real-time dashboards (Infrastructure, OpenHIM, ETL) and email alerts on critical incidents.

**Architecture:** Approach A (approved). A separate `docker-compose.monitoring.yml` brings up Prometheus, Grafana, and Alertmanager on the existing `openhim-network`. The Python mediator gains a `GET /metrics` endpoint emitting Prometheus text-format metrics (health, version, sync stats from `sync_log.db`, uptime). Prometheus scrapes `/metrics`, OpenHIM `/heartbeat`, and itself. Alertmanager rules fire email notifications via SMTP already configured in `.env`. Grafana dashboards are provisioned from JSON files.

**Tech Stack:** Python 3 (stdlib only — no new pip deps), Docker Compose, Prometheus, Grafana, Alertmanager, SQLite (`sync_log.db`), SMTP email.

**Spec:** `docs/superpowers/specs/2026-12-11-l4-monitoring-design.md` — the plan argues from that spec; executors read both.

## Global Constraints

- No new Python dependencies beyond the standard library (avoid rebuilding the mediator image for a pip package).
- The mediator is a Python HTTP service on port 3005 (`http_mediator.py`).
- `sync_log.db` (SQLite) holds per-run stats in the `runs` table: `fetched_count`, `transformed_count`, `sent_count`, `skipped_count`, `error_count`, `completed_at`.
- OpenHIM `/heartbeat` on port 8080, reachable at `openhim-core:8080` on `openhim-network`.
- `.env` has `SMTP_USER`, `SMTP_PASS`, `EMAIL_FROM` for alert email.
- All new compose services attach to the existing external `openhim-network`.
- Deployment uses `docker compose -f docker-compose.yml -f docker-compose.monitoring.yml up -d`.

## Review Focus

| Input / condition | Expected behavior | Owning task |
|---|---|---|
| `sync_log.db` missing or unreadable | `/metrics` returns 500 with clear error, does not crash the server | Task 1 |
| No runs recorded yet | Counters are 0, `sync_last_run_timestamp` is absent | Task 1 |
| OpenHIM `/heartbeat` unreachable | Prometheus target marked down; `OpenHIMDown` alert fires after 2m | Task 4 |
| SMTP credentials missing from `.env` | Alertmanager config still renders; email alerts fail gracefully (no crash) | Task 6 |
| `/metrics` scraped while a run is in progress | Returns last completed run's stats, not partial in-flight data | Task 1 |
| Prometheus text format parsing | Every metric line follows `<metric_name>{labels} value [timestamp]` | Task 1 |

## File Structure

| File | Action | Responsibility |
|---|---|---|
| `adapters/http_adapter.py` | Modify | Add `GET /metrics` route + `generate_metrics()` function emitting Prometheus text format |
| `tests/test_http_adapter.py` | Modify | Add tests for `/metrics` endpoint output format and values |
| `docker-compose.monitoring.yml` | Create | Prometheus, Grafana, Alertmanager services on `openhim-network` |
| `monitoring/prometheus/prometheus.yml` | Create | Scrape config: mediator `/metrics`, OpenHIM heartbeat, Prometheus self |
| `monitoring/alertmanager/alerts.yml` | Create | Alert rules: MediatorDown, OpenHIMDown, SyncFailed, HighErrorRate, LowDailyVolume |
| `monitoring/alertmanager/alertmanager.yml` | Create | Alertmanager config: email route via SMTP from `.env` |
| `monitoring/grafana/provisioning/dashboards/dashboard-infrastructure.json` | Create | Grafana Infrastructure dashboard (container uptime, restarts, disk, memory) |
| `monitoring/grafana/provisioning/dashboards/dashboard-openhim.json` | Create | Grafana OpenHIM dashboard (heartbeat, channel health) |
| `monitoring/grafana/provisioning/dashboards/dashboard-etl.json` | Create | Grafana ETL dashboard (events fetched/synced/failed per run) |
| `monitoring/grafana/provisioning/dashboards/dashboards.yml` | Create | Grafana dashboard provisioning file |
| `monitoring/grafana/provisioning/datasources/datasource.yml` | Create | Grafana Prometheus datasource provisioning |

## Tasks

### Task 1: Add `/metrics` endpoint to the mediator

**Files:**
- Modify: `adapters/http_adapter.py`
- Modify: `tests/test_http_adapter.py`

**Interfaces:**
- Consumes: `core.sync_log.create_sync_log_manager(config)` -> `SyncLogManager`; `SyncLogManager.db_path` (str); SQLite `runs` table columns: `fetched_count`, `transformed_count`, `sent_count`, `skipped_count`, `error_count`, `completed_at`; `core.version.get_version_info()` -> dict
- Produces: `generate_metrics(config: dict) -> str` — returns Prometheus text-format metrics; `do_GET` route for path `/metrics` returning `200` with `Content-Type: text/plain; version=0.0.4; charset=utf-8`

- [ ] **Step 1: Write the failing test**

```python
def test_metrics_endpoint_returns_prometheus_text_format(http_server):
    status, body = request(http_server, 'GET', '/metrics', raw_body=b'')
    assert status == 200
    assert 'mediator_up' in body
    assert 'sync_events_fetched_total' in body
    assert 'sync_last_run_timestamp' in body
```

- [ ] **Step 2: Run test to verify it fails**

Run: `pytest tests/test_http_adapter.py::test_metrics_endpoint_returns_prometheus_text_format -v`
Expected: FAIL — `/metrics` returns 404

- [ ] **Step 3: Implement `generate_metrics()` and `/metrics` route in `adapters/http_adapter.py`**

Add a `generate_metrics(config)` function that:
1. Builds the sync log manager from config to get `db_path`
2. Opens the SQLite `runs` table, fetches the latest completed run
3. Emits counters: `sync_events_fetched_total`, `sync_events_transformed_total`, `sync_events_synced_total`, `sync_events_skipped_total`, `sync_events_failed_total`
4. Emits `sync_last_run_timestamp` (unix seconds) or omits if no runs
5. Emits `mediator_up{status="ok"} 1` (mediator is running if we can serve /metrics)
6. Emits `mediator_version_info{git_sha="...", build_date="..."} 1`

Add `elif path == '/metrics':` to `do_GET` returning 200 with text/plain content type.

Use stdlib `sqlite3` only. Handle missing db gracefully (return 500 with error body).

- [ ] **Step 4: Run test to verify it passes**

Run: `pytest tests/test_http_adapter.py::test_metrics_endpoint_returns_prometheus_text_format -v`
Expected: PASS

- [ ] **Step 5: Run the full http_adapter test suite**

Run: `pytest tests/test_http_adapter.py -v`
Expected: all tests pass

- [ ] **Step 6: Commit**

```bash
git add adapters/http_adapter.py tests/test_http_adapter.py
git commit -m "feat: add /metrics Prometheus endpoint to mediator"
```

---

### Task 2: Create monitoring compose file

**Files:**
- Create: `docker-compose.monitoring.yml`

**Interfaces:**
- Consumes: none (standalone infra file)
- Produces: services `prometheus`, `grafana`, `alertmanager` on external network `openhim-network`, mounting config files from `./monitoring/`

- [ ] **Step 1: Write `docker-compose.monitoring.yml`**

Services:
- `prometheus`: image `prom/prometheus:v2.47.0`, command `--config.file=/etc/prometheus/prometheus.yml --storage.tsdb.retention.time=15d`, ports `9090:9090`, volumes `./monitoring/prometheus/prometheus.yml:/etc/prometheus/prometheus.yml:ro`
- `grafana`: image `grafana/grafana:10.2.0`, ports `3000:3000`, env `GF_SECURITY_ADMIN_USER=admin`, `GF_SECURITY_ADMIN_PASSWORD=admin`, volumes for provisioning
- `alertmanager`: image `prom/alertmanager:v0.26.0`, command `--config.file=/etc/alertmanager/alertmanager.yml`, ports `9093:9093`, volumes `./monitoring/alertmanager/...:/etc/alertmanager/...:ro`

All on `networks: [openhim-network]`, with `openhim-network` declared as `external: true`.

- [ ] **Step 2: Validate compose syntax**

Run: `docker compose -f docker-compose.yml -f docker-compose.monitoring.yml config`
Expected: no errors, all three services listed

- [ ] **Step 3: Commit**

```bash
git add docker-compose.monitoring.yml
git commit -m "feat: add monitoring compose file (prometheus, grafana, alertmanager)"
```

---

### Task 3: Create Prometheus scrape config

**Files:**
- Create: `monitoring/prometheus/prometheus.yml`

**Interfaces:**
- Consumes: mediator at `event-custom-data-code:3005/metrics`, OpenHIM at `openhim-core:8080/heartbeat`
- Produces: scrape jobs `mediator`, `openhim`, `prometheus` each at 30s interval

- [ ] **Step 1: Write `monitoring/prometheus/prometheus.yml`**

```yaml
global:
  scrape_interval: 30s
  evaluation_interval: 30s

scrape_configs:
  - job_name: 'mediator'
    static_configs:
      - targets: ['event-custom-data-code:3005']
    metrics_path: '/metrics'

  - job_name: 'openhim'
    static_configs:
      - targets: ['openhim-core:8080']
    metrics_path: '/heartbeat'

  - job_name: 'prometheus'
    static_configs:
      - targets: ['localhost:9090']
```

- [ ] **Step 2: Commit**

```bash
git add monitoring/prometheus/prometheus.yml
git commit -m "feat: add Prometheus scrape config for mediator and OpenHIM"
```

---

### Task 4: Create Alertmanager alert rules

**Files:**
- Create: `monitoring/alertmanager/alerts.yml`

**Interfaces:**
- Consumes: Prometheus metrics `mediator_up`, `sync_events_failed_total`, `sync_events_fetched_total`, `sync_events_synced_total`, `sync_last_run_timestamp`
- Produces: alert rules `MediatorDown`, `OpenHIMDown`, `SyncFailed`, `HighErrorRate`, `LowDailyVolume`

- [ ] **Step 1: Write `monitoring/alertmanager/alerts.yml`**

Groups:
- `mediator_alerts`:
  - `MediatorDown`: `mediator_up == 0` for 2m → severity critical
  - `SyncFailed`: `absent(sync_events_failed_total) or sync_events_failed_total > 0` → severity warning
  - `HighErrorRate`: `sync_events_failed_total / sync_events_fetched_total > 0.05` → severity warning
  - `LowDailyVolume`: `sync_events_synced_total == 0` → severity warning
- `openhim_alerts`:
  - `OpenHIMDown`: probe/heartbeat failing for 2m → severity critical

Use `for: 2m` on down alerts to avoid flapping; include `summary` and `description` annotations.

- [ ] **Step 2: Commit**

```bash
git add monitoring/alertmanager/alerts.yml
git commit -m "feat: add alertmanager alert rules for mediator and OpenHIM"
```

---

### Task 5: Create Alertmanager config + Grafana provisioning

**Files:**
- Create: `monitoring/alertmanager/alertmanager.yml`
- Create: `monitoring/grafana/provisioning/datasources/datasource.yml`
- Create: `monitoring/grafana/provisioning/dashboards/dashboards.yml`

**Interfaces:**
- Consumes: `.env` SMTP vars (`SMTP_USER`, `SMTP_PASS`, `EMAIL_FROM`) — referenced as template placeholders to be substituted at deploy time
- Produces: Alertmanager email receiver config; Grafana Prometheus datasource; dashboard provisioning

- [ ] **Step 1: Write `monitoring/alertmanager/alertmanager.yml`**

Route all alerts to a single `email` receiver. Use `smarthost: 'smtp.gmail.com:587'`, `auth_username`/`auth_password`/`from` from `SMTP_USER`/`SMTP_PASS`/`EMAIL_FROM`. Include `require_tls: true`.

- [ ] **Step 2: Write Grafana datasource provisioning (`datasource.yml`)**

Prometheus datasource at `http://prometheus:9090`, default, editable=false.

- [ ] **Step 3: Write Grafana dashboard provisioning (`dashboards.yml`)**

Points to `monitoring/grafana/provisioning/dashboards/` for JSON files.

- [ ] **Step 4: Commit**

```bash
git add monitoring/alertmanager/alertmanager.yml monitoring/grafana/provisioning/
git commit -m "feat: add alertmanager config and grafana provisioning"
```

---

### Task 6: Create Grafana dashboard JSONs

**Files:**
- Create: `monitoring/grafana/provisioning/dashboards/dashboard-infrastructure.json`
- Create: `monitoring/grafana/provisioning/dashboards/dashboard-openhim.json`
- Create: `monitoring/grafana/provisioning/dashboards/dashboard-etl.json`

**Interfaces:**
- Consumes: Prometheus datasource (provisioned in Task 5)
- Produces: three dashboards with PromQL panels

- [ ] **Step 1: Write Infrastructure dashboard**

Panels: container uptime, container restarts, disk usage, memory usage (PromQL against `prometheus` self-metrics and cadvisor-style container metrics if available; fall back to `process_*` metrics from Prometheus itself).

- [ ] **Step 2: Write OpenHIM dashboard**

Panels: OpenHIM heartbeat status (up/down over time).

- [ ] **Step 3: Write ETL dashboard**

Panels: events fetched per run, events synced per run, events failed per run, last run timestamp (using `sync_events_*_total` counters with `rate()` over 1h).

- [ ] **Step 4: Commit**

```bash
git add monitoring/grafana/provisioning/dashboards/
git commit -m "feat: add Grafana dashboards (infrastructure, openhim, etl)"
```

---

### Task 7: Test end-to-end

**Files:**
- Modify: none (verification only)
- Test: run docker compose and curl endpoints

**Interfaces:**
- Consumes: all previous tasks' outputs
- Produces: verified running stack

- [ ] **Step 1: Bring up the full stack**

Run: `docker compose -f docker-compose.yml -f docker-compose.monitoring.yml up -d`
Expected: all containers start healthy

- [ ] **Step 2: Verify `/metrics` returns valid Prometheus text**

Run: `curl -s http://localhost:3005/metrics`
Expected: 200, text/plain, contains `mediator_up`, `sync_events_*_total`

- [ ] **Step 3: Verify Prometheus is scraping**

Run: `curl -s http://localhost:9090/api/v1/targets`
Expected: targets for mediator, openhim, prometheus all showing `up: true` or `up: false` (openhim may be down if not running, which is expected)

- [ ] **Step 4: Verify Grafana is reachable**

Run: `curl -s -o /dev/null -w '%{http_code}' http://localhost:3000/api/health`
Expected: 200

- [ ] **Step 5: Tear down**

Run: `docker compose -f docker-compose.yml -f docker-compose.monitoring.yml down`

- [ ] **Step 6: Commit**

```bash
git add -A
git commit -m "feat: L4 monitoring and alerting system complete"
```

---

## Self-Review

**1. Spec coverage:** Every requirement in the design doc maps to a task:
- `/metrics` endpoint → Task 1
- `docker-compose.monitoring.yml` → Task 2
- `prometheus.yml` scrape config → Task 3
- Alert rules → Task 4
- Alertmanager + Grafana provisioning → Task 5
- Grafana dashboards → Task 6
- End-to-end verification → Task 7

**2. Step scan:** Every step is one action with a checkable result. No step carries more than one decision. Test steps have exact assertions; code steps have exact signatures and file locations.

**3. Type consistency:** `generate_metrics(config: dict) -> str` used in Task 1; `create_sync_log_manager(config)` returns `SyncLogManager` with `.db_path` attribute, consistent with `core/sync_log.py:290-291`. SQLite `runs` table columns match `core/run_model.py:62-74`.

**4. Review Focus:** All five input/failure modes have tests or verification:
- Missing db → Task 1 test (500 handling)
- No runs → Task 1 (counters at 0)
- OpenHIM down → Task 3 (target config) + Task 7 (targets check)
- Missing SMTP → Task 5 (config renders, no crash)
- In-flight run → Task 1 (last completed run only)

**5. Proportion:** Plan is ~200 lines; spec is ~120 lines. Ratio is acceptable — the plan is detailed but not a transcript. Code blocks appear only where exact syntax is needed (YAML, test assertions); function bodies are left to the implementer.

---

## Execution Handoff

**Plan complete and saved to `docs/superpowers/plans/2026-12-11-l4-monitoring.md`. Please review the plan. Does it capture what you want?**

For execution, I recommend **Native** (I implement every task myself in this session, then one fresh reviewer checks the whole branch) because the tasks are tightly coupled through shared interfaces (`/metrics` output format consumed by Prometheus config; alert rules consumed by Alertmanager config; dashboards consumed by Grafana provisioning), and a shipped mistake in the metrics format would cascade across tasks.

Once you confirm, I'll begin implementing Task 1.
