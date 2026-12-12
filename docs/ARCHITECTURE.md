# event-custom-data-code Mediator - Architecture Specification

## Overview

This OpenHIM mediator exports events from DHIS2, transforms them by replacing orgUnit UIDs with custom codes (code_bunec), tracks synchronization state with deduplication, and routes transformed events to the target system (SIGEC BUNEC) via OpenHIM channel routing.

---

## Architecture Diagram

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                           OPENHIM MEDIATOR ARCHITECTURE                          │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                  │
│  ┌──────────────┐     ┌──────────────────┐     ┌────────────────────────────┐  │
│  │   OpenHIM    │────▶│  event-orgunit   │────▶│         DHIS2              │  │
│  │   Core       │     │  custom-code     │     │  (via OpenHIM channel)     │  │
│  │   (router)   │     │  Mediator        │     │                            │  │
│  └──────────────┘     └────────┬─────────┘     └────────────────────────────┘  │
│                               │                                             │
│                               │ 1. GET /api/tracker/events                   │
│                               │    (with query params)                       │
│                               │                                             │
│                               ▼                                             │
│                    ┌────────────────────┐                                   │
│                    │  Mapping Resolution │                                   │
│                    │  (CSV or DHIS2)     │                                   │
│                    └────────┬────────────┘                                   │
│                             │                                               │
│                             ▼                                               │
│                    ┌────────────────────┐                                   │
│                    │  Event Transformation│                                   │
│                    │  (orgUnit UID → code) │                                  │
│                    └────────┬────────────┘                                   │
│                             │                                               │
│                             ▼                                               │
│                    ┌────────────────────┐                                   │
│                    │  Sync Log Manager   │                                   │
│                    │  (SQLite + dedup)   │                                   │
│                    └────────┬────────────┘                                   │
│                             │                                               │
│                             ▼                                               │
│                    ┌────────────────────┐                                   │
│                    │  Response Builder   │                                   │
│                    │  (events + metadata)│                                   │
│                    └────────┬────────────┘                                   │
│                             │                                               │
│                             ▼                                               │
│                    ┌────────────────────┐                                   │
│                    │    OpenHIM Core     │                                   │
│                    │  (HTTP response)    │                                   │
│                    └────────┬────────────┘                                   │
│                             │                                               │
│                             │ 2. Route to target channel                    │
│                             │    (if TARGET_SYSTEM_CHANNEL configured)      │
│                             ▼                                               │
│                    ┌────────────────────┐                                   │
│                    │  SIGEC BUNEC        │                                   │
│                    │  (via OpenHIM ch.)  │                                   │
│                    └────────────────────┘                                   │
│                                                                                  │
└─────────────────────────────────────────────────────────────────────────────────┘
```

---

## Components

### 1. Core Module (`core/`)

| Component | File | Responsibility |
|-----------|------|----------------|
| Configuration | `config.py` | Load env vars, validate config, apply overrides |
| DHIS2 Client | `dhis2_client.py` | HTTP client with Basic Auth / PAT (Bearer) |
| Mapping | `mapping.py` | Load orgUnit→code mapping from CSV or DHIS2 |
| Transformer | `transformer.py` | Replace orgUnit UID with custom code |
| Sync Log | `sync_log.py` | SQLite-based sync tracking, dedup, rotation |
| Target Client | `target_client.py` | Optional client for manual POST (security hardened) |

### 2. Adapters (`adapters/`)

| Adapter | File | Responsibility |
|---------|------|----------------|
| OpenHIM CLI | `openhim_adapter.py` | stdin/stdout protocol and shared `execute_mediator()` core |
| HTTP | `http_adapter.py` | HTTP endpoint, safe-override validation, health check, threaded server |
| HTTP entrypoint | `http_mediator.py` | Long-running service entrypoint used by Docker Compose |
| OpenFn | `openfn_adapter.py` | State-based adapter for OpenFn |

### 3. HTTP Adapter Contract

OpenHIM channels can route to the HTTP service at
`http://event-custom-data-code:3005/`. The server accepts:

| Method | Path | Purpose |
|--------|------|---------|
| `POST` | `/` or `/event-custom-data-code` | Execute the mediator |
| `GET` | `/`, `/health`, `/healthz` | Health check |

Request bodies may be `{}`, `{"config": {...}}`, or a direct safe-override
object. Only query/transform settings can be overridden over HTTP:
`events_query_params`, `event_query_default`, `page_size`, `transform_cec`,
`transform_dataelements`, `transform_options`, and `sync_duplicate_mode`
(`skip`, `update`, `force`; `prompt` is rejected). Credentials, URLs, mapping
paths, and the sync DB path remain server-controlled.

The HTTP adapter defaults to `sync_duplicate_mode=skip`. Status codes are
`200` success, `400` invalid request, `404` unknown path, `405` method not
allowed, `413` body too large, `422` mapping configuration error, `502`
upstream DHIS2 error, and `500` internal error.

POST requests are serialized inside the HTTP process to protect the SQLite sync
log and avoid concurrent full exports. A second POST waits for the current
export to finish.

The HTTP adapter does not send OpenHIM heartbeats. Registration remains
visibility-only in the OpenHIM console until a heartbeat sender is added.

---

## Data Flow

### Input (HTTP or stdin/stdout)
```json
{
  "config": {
    "events_query_params": "program=xxx&orgUnit=yyy",
    "page_size": 1000,
    "sync_duplicate_mode": "skip"
  }
}
```

HTTP requests may also pass safe keys directly, without the `config` wrapper.
Credentials and server-controlled settings cannot be overridden over HTTP.

### Processing Steps

1. **Configuration Loading**
   - Load `.env` file
   - HTTP adapter validates safe config overrides (stdin adapter passes message config)
   - Apply overrides and validate required config

2. **DHIS2 Connection**
   - Initialize DHIS2Client (PAT > Basic Auth)
   - Connection via OpenHIM channel (`OPENHIM_DHIS2_CHANNEL`)

3. **Mapping Resolution**
   - If `MAPPING_CSV_PATH` set → load CSV (authoritative, no DHIS2 call)
   - Else → query DHIS2 organisationUnits for attribute `code_bunec`

4. **Event Fetching**
   - GET `/api/tracker/events` with query params
   - Pagination handled (DHIS2 ignores `paging=false`, uses `pageSize`)

5. **Transformation**
   - For each event: `event.orgUnit = attr_map[event.orgUnit]`
   - Track replaced/missing counts

6. **Sync Logging & Deduplication**
   - Compute content hash (SHA256 of relevant fields)
   - Check SQLite for existing sync by `event_uid` + `org_unit_uid`
   - Handle duplicates per `SYNC_DUPLICATE_MODE`:
     - `prompt` → interactive confirmation
     - `skip` → auto-skip
     - `update` → auto-re-sync
     - `force` → bypass check

7. **Sync Confirmation**
   - Mode `dhis2_get` (default): confirmed on DHIS2 GET 200 OK
   - Mode `target_post` (legacy): confirmed on target POST 200 OK

8. **Response Building**
   - Return transformed events + metadata
   - Include `targetSystemChannel` for OpenHIM routing

### Output (HTTP response or stdout)
```json
{
  "events": [
    {
      "event": "evt_123",
      "orgUnit": "CODE_BUNEC_001",
      "program": "prog_456",
      "programStage": "stage_789",
      "dataValues": [{"dataElement": "de_1", "value": "10"}],
      "status": "COMPLETED"
    }
  ],
  "metadata": {
    "totalEvents": 1240,
    "replacedCount": 1240,
    "missingCount": 0,
    "syncedCount": 1235,
    "skippedCount": 5,
    "failedCount": 0,
    "syncStats": {"synced": 1235, "failed": 2, "pending": 0},
    "syncConfirmationMode": "dhis2_get",
    "targetSystemChannel": "/sigec-bunec-events"
  }
}
```

---

## Mappings

### 1. OrgUnit UID → Custom Code (code_bunec)

**Source Options:**
- **CSV File** (`MAPPING_CSV_PATH`): Authoritative, no DHIS2 call
  - Columns: `orgUnit_uid` (or custom) → `custom_code` (or custom)
- **DHIS2 Attribute** (default): Query organisationUnits for attribute `code_bunec`
  - Tries: code filter → UID filter → explicit ATTRIBUTE_ID

**Output:** `Dict[orgUnit_UID] → custom_code`

### 2. CEC Attribute (Facility Level)

**Source:** DHIS2 organisationUnit attribute `cec` (configurable via `CEC_ATTRIBUTE_CODE` / `CEC_ATTRIBUTE_ID`)

**Note:** CEC is independent of the orgUnit CSV mapping. It is still resolved
from DHIS2 when `MAPPING_CSV_PATH` is configured, unless `TRANSFORM_CEC=false`.

**Transformation:** Add `cec` field to each event payload
```python
event['cec'] = cec_map.get(event['orgUnit'])  # original UID before transform
```

### 3. DataElement & Option Mapping (DHIS2 → SIGEC BUNEC)

**Source:** CSV files in `mappings/`
- `mappings/dataelement_mapping.csv`: `dhis2_id` → `sigec_id` + `dhis2_name` → `sigec_name`
- `mappings/option_mapping.csv`: `dhis2_option_code` → `sigec_option_code`

**Transformation:**
```python
# DataElements
for dv in event['dataValues']:
    if dv['dataElement'] in de_map:
        dv['dataElement'] = de_map[dv['dataElement']]
    
    # Options
    if dv['value'] in option_map:
        dv['value'] = option_map[dv['value']]
```

**Enable/Disable Flags:**
- `TRANSFORM_DATAELEMENTS=true|false`
- `TRANSFORM_OPTIONS=true|false`
- `TRANSFORM_CEC=true|false`

---

## Sync Log & Deduplication

### Database Schema (SQLite)

```sql
CREATE TABLE sync_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    event_uid TEXT NOT NULL,
    org_unit_uid TEXT NOT NULL,      -- Original UID before transformation
    content_hash TEXT NOT NULL,       -- SHA256 of relevant event fields
    status TEXT NOT NULL,             -- pending | synced | failed | skipped
    target_system TEXT,
    request_payload TEXT,             -- JSON
    response_status INTEGER,
    response_body TEXT,
    error_message TEXT,
    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
    synced_at TIMESTAMP,
    UNIQUE(event_uid, org_unit_uid, content_hash)
);

CREATE INDEX idx_sync_lookup ON sync_log(event_uid, org_unit_uid);
CREATE INDEX idx_sync_status ON sync_log(status);
```

### Content Hash Fields
```python
relevant_fields = {
    'event', 'orgUnit', 'program', 'programStage', 'dataValues', 'status'
}
# Excludes: created, lastUpdated, orgUnitName, etc.
```

### Duplicate Handling

| Mode | Behavior |
|------|----------|
| `prompt` | Interactive: [u]pdate / [s]kip / [a]ll update / [k]ip all / [f]orce |
| `skip` | Auto-skip duplicates |
| `update` | Auto-re-sync duplicates |
| `force` | Bypass duplicate check |

### Log Rotation

- **Trigger:** DB file > `SYNC_LOG_ROTATION_SIZE_MB` (default 10MB)
- **Action:** Move DB → timestamped file → gzip compress
- **Retention:** Delete rotated logs > `SYNC_LOG_RETENTION_DAYS` (default 30 days)

---

## Security Features

### Target System Client (`target_client.py`)

| Feature | Implementation |
|---------|----------------|
| **SSRF Protection** | DNS resolution + IP blocklist (private ranges) |
| **TLS Verification** | Enabled by default, explicit `TARGET_SYSTEM_ALLOW_INSECURE_SSL=true` required to disable |
| **Credential Sanitization** | URLs logged without userinfo component |
| **Redirect Blocking** | `max_redirects=0`, `allow_redirects=False` |
| **Auth Methods** | Basic Auth, Bearer token, Custom header (API Key priority) |

### Blocked IP Ranges
- `127.0.0.0/8` (loopback)
- `::1/128` (IPv6 loopback)
- `169.254.0.0/16` (link-local)
- `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16` (RFC1918)
- `fc00::/7` (IPv6 ULA), `fe80::/10` (IPv6 link-local)

---

## Configuration Reference

### Required
```bash
DHIS2_BASE_URL=http://165.211.23.6:5001
OPENHIM_DHIS2_CHANNEL=/dhis2-api
ATTRIBUTE_CODE=code_bunec
EVENTS_QUERY_PARAMS="orgUnit=cfCqpzvsgXZ&orgUnitMode=DESCENDENTS&programStage=k0wtavEb314&fields=event,orgUnit,program,programStage,dataValues,status"
# Auth (one of):
DHIS2_USER=user
DHIS2_PASS=pass
# OR
DHIS2_PAT=your_pat_token
```

### Optional - Mapping
```bash
MAPPING_CSV_PATH=mappings/orgunit_mapping.csv
MAPPING_CSV_DELIMITER=,
MAPPING_CSV_UID_COL=orgUnit_uid
MAPPING_CSV_CODE_COL=custom_code
CEC_ATTRIBUTE_CODE=cec
# CEC_ATTRIBUTE_ID=
```

### Optional - Transformations
```bash
TRANSFORM_DATAELEMENTS=true
TRANSFORM_OPTIONS=true
TRANSFORM_CEC=true
DATAELEMENT_MAPPING_CSV_PATH=
OPTION_MAPPING_CSV_PATH=
DATAELEMENT_MAPPING_CSV_DELIMITER=,
OPTION_MAPPING_CSV_DELIMITER=,
```

### Optional - Sync Log
```bash
SYNC_DB_PATH=sync_log.db
SYNC_LOG_ROTATION_SIZE_MB=10
SYNC_LOG_RETENTION_DAYS=30
SYNC_DUPLICATE_MODE=prompt  # prompt|skip|update|force
```

### Optional - Target System (SIGEC BUNEC)
```bash
TARGET_SYSTEM_NAME=SIGEC-BUNEC
TARGET_SYSTEM_CHANNEL=/sigec-bunec-events
SYNC_CONFIRMATION_MODE=dhis2_get  # dhis2_get|target_post

# For separate mediator / manual POST
TARGET_SYSTEM_URL=https://sigec.example.org
TARGET_SYSTEM_API_KEY=your_key
TARGET_SYSTEM_API_KEY_HEADER=Authorization  # or X-API-Key
# OR
TARGET_SYSTEM_USER=user
TARGET_SYSTEM_PASS=pass

TARGET_SYSTEM_TIMEOUT=30
TARGET_SYSTEM_VERIFY_SSL=true
TARGET_SYSTEM_ALLOW_INSECURE_SSL=false
TARGET_SYSTEM_ALLOW_PRIVATE_IPS=false
```

---

## Deployment

### Docker
```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
USER 1000
ENTRYPOINT ["python", "-m", "adapters.openhim_adapter"]
```

### Docker Compose
```yaml
services:
  event-custom-data-code:
    build: .
    environment:
      - DHIS2_BASE_URL=${DHIS2_BASE_URL}
      - OPENHIM_DHIS2_CHANNEL=${OPENHIM_DHIS2_CHANNEL}
      # ... all env vars
    networks:
      - openhim-network
    restart: unless-stopped
    healthcheck:
      test: ["CMD", "python", "-c", "import sys; sys.exit(0)"]
      interval: 30s
      timeout: 10s
```

### Systemd Timer (Daily at 2 AM)
```ini
[Unit]
Description=Daily event export
[Timer]
OnCalendar=*-*-* 02:00:00
Persistent=true
[Install]
WantedBy=timers.target
```

---

## Testing

### Unit Tests
- `tests/test_config.py` - Configuration loading/validation
- `tests/test_mapping.py` - CSV/DHIS2 mapping resolution
- `tests/test_transformer.py` - Event transformation logic
- `tests/test_sync_log.py` - Sync log, dedup, rotation

### Integration Tests
- DHIS2 connection with test credentials
- Full mediator run with sample events
- Duplicate detection scenarios
- Log rotation verification

---

## Monitoring & Observability

### Monitoring & Alerting (L4)

A full Prometheus + Grafana + Alertmanager monitoring stack is deployed alongside the mediator via `docker-compose.monitoring.yml`. Full documentation is in [`docs/monitoring.md`](monitoring.md).

**Key components:**
- **Mediator `/metrics` endpoint** (`GET /metrics` on port 3005) — Prometheus text-format metrics read from `sync_log.db`: `mediator_up`, `sync_runs_total{status}`, `sync_events_*_total`, `sync_last_run_timestamp`, `sync_duration_seconds`, `db_size_bytes`
- **Prometheus** — scrapes mediator `/metrics`, OpenHIM `/heartbeat` via Blackbox Exporter, Node Exporter, cAdvisor, and self
- **Alertmanager** — email notifications via SMTP (`ALERT_EMAIL`/`ALERT_EMAIL_PASSWORD` from `.env`)
- **Grafana** — three provisioned dashboards: Infrastructure, OpenHIM, ETL

**Alert rules:**
| Alert | Condition | Severity |
|-------|-----------|----------|
| `MediatorDown` | `up{job="mediator"} == 0` for 2m | critical |
| `OpenHIMDown` | `probe_success == 0` for 2m | critical |
| `SyncFailed` | `increase(sync_runs_total{status="failed"}[15m]) > 0` for 1m | critical |
| `HighErrorRate` | error/fetch rate > 10% for 5m | warning |
| `LowDailyVolume` | `< 10 events/24h` | warning |

**Deploy:**
```bash
docker compose -f docker-compose.yml -f docker-compose.monitoring.yml up -d
```

The stack runs on the existing external `openhim-network`. On the remote VPS (`165.211.23.6`), monitoring files are synced to `/home/minsantebunec/monitoring/deploy/monitoring/` and deployed via `./deploy-monitoring.sh`.

### Logs
- Structured JSON logging (configurable)
- Sync stats in metadata output
- Security warnings for TLS/SSRF

### Health Checks
- DHIS2 connectivity
- Target system connectivity (optional)
- Sync DB accessibility
