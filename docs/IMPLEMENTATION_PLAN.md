# Implementation Plan - event-custom-data-code Mediator

## Current Status

**Implementation state: Phases 1-4 complete, Phases 5-8 planned (not yet started)**

> **Important:** Phases 5-8 have NOT been implemented yet. Do not assume any Phase 5-8 feature exists in the codebase. All Phases 5-8 tasks are pending execution.

| Phase | Status | Description |
|-------|--------|-------------|
| 1. Core Infrastructure | ✅ Done | Config, DHIS2 Client, Mapping, Transformer |
| 2. Sync Log & Deduplication | ✅ Done | SQLite sync tracking, content hashing, rotation |
| 3. Target System Integration | ✅ Done | OpenHIM channel routing, auth methods |
| 4. Security Hardening | ✅ Done | SSRF, TLS, sanitized logging |
| 5. CEC Attribute | 🔄 Planned | Add CEC to events |
| 6. DataElement/Option Transform | 🔄 Planned | DHIS2→SIGEC mapping |
| 7. OpenFn Adapter | 🔄 Planned | State-based adapter |
| 8. Deployment & Tests | 🔄 Planned | Docker, systemd, CI/CD |

**What's actually in the codebase (Phases 1-4 only):**
- `core/config.py` - Env loading, validation, overrides
- `core/dhis2_client.py` - Basic Auth + PAT (Bearer)
- `core/mapping.py` - CSV (authoritative) + DHIS2 attribute lookup
- `core/transformer.py` - orgUnit UID → custom_code replacement
- `core/sync_log.py` - SQLite sync log with content-hash dedup + rotation
- `core/target_client.py` - SSRF/TLS hardened target client
- `adapters/openhim_adapter.py` - stdin/stdout OpenHIM protocol
- Dockerfile, docker-compose.yml, deploy.sh, run_daily.sh
- ARCHITECTURE.md, DEPLOYMENT.md, MASTER_TASK_PLAN.md

---

## Completed Features (Phases 1-4)

### Phase 1: Core Infrastructure ✅
- `core/config.py` - Env loading, validation, overrides
- `core/dhis2_client.py` - Basic Auth + PAT (Bearer)
- `core/mapping.py` - CSV (authoritative) + DHIS2 attribute lookup
- `core/transformer.py` - orgUnit UID → custom_code replacement
- `adapters/openhim_adapter.py` - stdin/stdout OpenHIM protocol

### Phase 2: Sync Log & Deduplication ✅
- `core/sync_log.py` - SQLite with:
  - Content hash (SHA256) for change detection
  - Duplicate detection by `event_uid` + `org_unit_uid`
  - Interactive prompt / auto modes (skip/update/force)
  - Log rotation (size-based + gzip + retention)
  - Sync stats tracking

### Phase 3: Target System Integration ✅
- OpenHIM channel routing (`TARGET_SYSTEM_CHANNEL`)
- Sync confirmation on DHIS2 GET 200 OK (default)
- Legacy mode for target POST confirmation
- Metadata includes `targetSystemChannel` for OpenHIM routing

### Phase 4: Security Hardening ✅
- SSRF protection: DNS resolution + private IP blocklist
- TLS verification enabled by default, explicit opt-in to disable
- URL sanitization in logs (removes credentials)
- Redirect blocking
- Auth: Basic + Bearer + Custom header (API Key priority)

---

## Pending Features (Phases 5-8)

### Phase 5: CEC Attribute Mapping

**Files to Create/Modify:**
```
core/
├── mapping.py          # Add CEC attribute fetching
├── transformer.py      # Add CEC to event payload
└── config.py           # Add CEC config options
```

**Implementation Steps:**
1. Add `CEC_ATTRIBUTE_CODE` config (default: `cec`)
2. In `resolve_attribute_map()` or new function, fetch CEC for orgUnits
3. In `transform_events()`, add `cec` field to each event:
   ```python
   event['cec'] = cec_map.get(original_org_unit_uid)
   ```
4. Add enable/disable flag: `TRANSFORM_CEC=true|false`
5. Resolve CEC independently of the orgUnit CSV mapping; set
   `TRANSFORM_CEC=false` to skip the DHIS2 attribute lookup.

**Config:**
```bash
CEC_ATTRIBUTE_CODE=cec
# CEC_ATTRIBUTE_ID=
TRANSFORM_CEC=true
```

---

### Phase 6: DataElement & Option Transformation

**Files to Create/Modify:**
```
core/
├── mapping.py              # Add dataelement/option mapping loaders
├── transformer.py          # Add transformation logic
├── config.py               # Add config options
mappings/
├── dataelement_mapping.csv # dhis2_id,sigec_id,dhis2_name,sigec_name
└── option_mapping.csv      # dhis2_option_code,sigec_option_code
```

**Implementation Steps:**

1. **DataElement Mapping:**
   - CSV columns: `dhis2_id`, `sigec_id`, `dhis2_name`, `sigec_name`
   - Transform: `dv['dataElement'] = de_map.get(dv['dataElement'])`
   - Flag: `TRANSFORM_DATAELEMENTS=true|false`

2. **Option Mapping:**
   - CSV columns: `dhis2_option_code`, `sigec_option_code`
   - Transform: `dv['value'] = option_map.get(dv['value'])`
   - Flag: `TRANSFORM_OPTIONS=true|false`

3. **Integration:**
   - Load mappings in `run_mediator()` after orgUnit mapping
   - Apply in `transform_events()` or new `transform_dataelements()` function
   - Log transformation stats in metadata

**Config:**
```bash
TRANSFORM_DATAELEMENTS=true
TRANSFORM_OPTIONS=true
DATAELEMENT_MAPPING_CSV_PATH=mappings/dataelement_mapping.csv
OPTION_MAPPING_CSV_PATH=mappings/option_mapping.csv
DATAELEMENT_MAPPING_CSV_DELIMITER=,
OPTION_MAPPING_CSV_DELIMITER=,
```

---

### Phase 7: OpenFn Adapter

**Files to Create/Modify:**
```
adapters/
├── openfn_adapter.py       # State-based adapter
```

**Implementation Steps:**
1. Implement OpenFn protocol:
   - Read state from stdin (JSON)
   - Write state to stdout (JSON)
2. State structure:
   ```json
   {
     "lastSync": "2026-01-15T02:00:00Z",
     "lastEventId": "evt_12345",
     "cursor": "2026-01-15T02:00:00Z"
   }
   ```
3. Use existing `run_mediator()` logic but with state-based query params
4. Support incremental sync via `updatedAfter` parameter

**Config:**
```bash
OPENFN_STATE_PATH=state.json
OPENFN_CURSOR_FIELD=updatedAt
```

---

### Phase 8: Deployment, Testing & CI/CD

#### 8.1 Docker & Docker Compose
```yaml
# docker-compose.yml
services:
  event-custom-data-code:
    build: .
    env_file: .env
    networks:
      - openhim-network
    restart: unless-stopped
    healthcheck:
      test: ["CMD", "python", "-c", "import sys; sys.exit(0)"]
      interval: 30s
      timeout: 10s
    logging:
      driver: json-file
      options:
        max-size: "10m"
        max-file: "3"
```

#### 8.2 Systemd Service + Timer
```ini
# /etc/systemd/system/event-orgunit-custom-code.service
[Unit]
Description=event-orgunit-custom-code mediator
After=docker.service
Requires=docker.service

[Service]
Type=oneshot
WorkingDirectory=/opt/openhim-mediators/event-custom-data-code
ExecStart=/usr/bin/env bash /opt/openhim-mediators/event-custom-data-code/run_daily.sh --cron

# /etc/systemd/system/event-orgunit-custom-code.timer
[Unit]
Description=Daily event export at 2 AM
[Timer]
OnCalendar=*-*-* 02:00:00
Persistent=true
[Install]
WantedBy=timers.target
```

#### 8.3 Test Suite
```
tests/
├── conftest.py
├── test_config.py           # Config loading, validation
├── test_dhis2_client.py     # Auth methods, error handling
├── test_mapping.py          # CSV/DHIS2 mapping, CEC
├── test_transformer.py      # orgUnit, CEC, dataelements, options
├── test_sync_log.py         # CRUD, dedup, rotation, content hash
├── test_target_client.py    # Auth, SSRF, TLS, sanitization
├── test_openhim_adapter.py  # Full flow, edge cases
└── test_openfn_adapter.py   # State handling
```

#### 8.4 CI/CD Pipeline (GitHub Actions)
```yaml
# .github/workflows/ci.yml
name: CI
on: [push, pull_request]
jobs:
  test:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: '3.11' }
      - run: pip install -r requirements.txt -r requirements-dev.txt
      - run: pytest tests/ -v --cov=core --cov=adapters
      - run: docker build -t event-custom-data-code .
      
  deploy:
    needs: test
    if: github.ref == 'refs/heads/main'
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - name: Deploy to VPS
        run: ./deploy.sh --server vps --env-file .env.prod
```

---

## Task Breakdown

### Phase 5: CEC Attribute (2-3 days)

| Task | Estimate | Dependencies |
|------|----------|--------------|
| Add CEC config to config.py | 0.5 day | - |
| Add CEC fetching to mapping.py | 1 day | mapping.py |
| Add CEC to transformer.py | 0.5 day | transformer.py |
| Update openhim_adapter.py | 0.5 day | adapter |
| Unit tests | 0.5 day | - |

### Phase 6: DataElement/Option Transform (3-4 days)

| Task | Estimate | Dependencies |
|------|----------|--------------|
| Create CSV schemas | 0.5 day | - |
| Add mapping loaders to mapping.py | 1 day | mapping.py |
| Add transform logic to transformer.py | 1 day | transformer.py |
| Add config options | 0.5 day | config.py |
| Integration tests | 1 day | - |

### Phase 7: OpenFn Adapter (2-3 days)

| Task | Estimate | Dependencies |
|------|----------|--------------|
| Implement openfn_adapter.py | 1.5 days | openhim_adapter.py |
| State management (cursor, lastSync) | 1 day | - |
| Unit tests | 0.5 day | - |

### Phase 8: Deployment & CI/CD (3-4 days)

| Task | Estimate | Dependencies |
|------|----------|--------------|
| Dockerfile + docker-compose.yml | 1 day | - |
| Systemd service + timer | 0.5 day | - |
| Test suite expansion | 1.5 days | Phases 5-7 |
| GitHub Actions CI/CD | 1 day | - |
| Documentation (README, DEPLOYMENT.md) | 1 day | - |

---

## Total Timeline

| Phase | Duration | Cumulative |
|-------|----------|------------|
| 1-4 (Done) | - | Done |
| 5. CEC | 2-3 days | 2-3 days |
| 6. DataElement/Option | 3-4 days | 5-7 days |
| 7. OpenFn Adapter | 2-3 days | 7-10 days |
| 8. Deployment/CI/CD | 3-4 days | 10-14 days |

**Total: ~2-3 weeks for complete implementation**

---

## Detailed Execution Plan

See **[MASTER_TASK_PLAN.md](./MASTER_TASK_PLAN.md)** for:
- Task-level breakdown with time estimates per agent
- Parallel execution groups and critical path analysis
- Agent resource plan (9 specialized agents, ~125 agent-hours)
- Gantt-style 3-week timeline
- Execution commands for agent orchestration
- Risk buffers and success metrics

---

## Risk Mitigation

| Risk | Mitigation |
|------|------------|
| DHIS2 API changes | Version pinning, integration tests |
| CSV mapping errors | Validation at load time, clear error messages |
| Sync log DB corruption | WAL mode, backup on rotation |
| SSRF bypass | Defense in depth: DNS + IP block + redirect block |
| TLS cert issues | Allow-insecure flag with loud warning |

---

## Definition of Done

Each feature is complete when:
- [ ] Unit tests pass (>80% coverage)
- [ ] Integration tests pass
- [ ] Security review passed
- [ ] Documentation updated (ARCHITECTURE.md, DEPLOYMENT.md)
- [ ] Deployed to staging VPS
- [ ] Manual verification on staging