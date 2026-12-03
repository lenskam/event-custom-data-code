# Event OrgUnit Custom Code Mediator

OpenHIM mediator that exports DHIS2 tracker events, transforms orgUnit UIDs to custom code values (e.g., code_bunec), attaches CEC attribute values, transforms DataElement IDs and Option codes, and routes transformed events to SIGEC BUNEC via OpenHIM channel routing.

## Overview

This mediator implements both the OpenHIM mediator protocol (stdin/stdout JSON)
and an HTTP adapter for OpenHIM channel routing:

1. **Fetch events** from DHIS2 tracker API with configurable query parameters
2. **Resolve orgUnit mapping** from CSV file or DHIS2 org unit attribute
3. **Transform events** by replacing orgUnit UIDs with custom codes
4. **Attach CEC values** from DHIS2 org unit attributes to events
5. **Transform DataElement IDs** and **Option codes** in event dataValues via CSV mappings
6. **Track synchronization state** with SQLite sync log and deduplication
7. **Route events** to SIGEC BUNEC via OpenHIM channel routing

## Architecture

```
DHIS2 → Mediator → OpenHIM Channel → SIGEC BUNEC
  ↑         ↑           ↑
Fetch   Transform   Route
Events  Events      Events
```

### Components

| Component | Responsibility |
|-----------|---------------|
| `core/config.py` | Environment configuration with validation |
| `core/dhis2_client.py` | DHIS2 API client (Basic Auth, PAT Bearer) |
| `core/mapping.py` | CSV and DHIS2 attribute mapping resolution |
| `core/transformer.py` | Event transformation (orgUnit, CEC, DataElement, Option) |
| `core/sync_log.py` | SQLite sync log with deduplication and content hashing |
| `core/target_client.py` | Target system client with SSRF/TLS security |
| `adapters/openhim_adapter.py` | OpenHIM stdin/stdout adapter and shared execution core |
| `adapters/http_adapter.py` | HTTP endpoint, request validation, health check, and server |
| `adapters/openfn_adapter.py` | OpenFn state-based adapter protocol |
| `http_mediator.py` | Long-running HTTP service entrypoint |

## Features

- **DHIS2 Integration**: Basic Auth or Personal Access Token (PAT) authentication
- **OrgUnit Mapping**: CSV file (authoritative) or DHIS2 org unit attribute lookup
- **CEC Attachment**: Attach CEC attribute values from DHIS2 to events
- **DataElement Transformation**: Replace DHIS2 data element IDs with SIGEC IDs
- **Option Code Transformation**: Replace DHIS2 option codes with SIGEC option codes
- **Sync Log**: SQLite-based synchronization tracking with deduplication
- **Duplicate Detection**: 4 modes (prompt, skip, update, force)
- **OpenHIM Channel Routing**: Route events via OpenHIM channel instead of direct HTTP
- **HTTP Adapter**: Long-running `POST /event-custom-data-code` endpoint for OpenHIM routing
- **Health Endpoint**: `GET /health` for Docker and OpenHIM health checks
- **SSRF Protection**: DNS resolution + private IP blocklist
- **TLS Verification**: Enabled by default, explicit opt-in for insecure
- **Log Rotation**: Size-based (10MB) + gzip compression + 30-day retention

## Installation

### Prerequisites

- Python 3.11+
- DHIS2 server with API access
- OpenHIM core (for mediator routing)

### Docker Deployment

```bash
# Clone the repository
git clone <repository-url>
cd event-custom-data-code

# Copy environment template
cp .env.example .env
# Edit .env with your configuration

# Build and run the HTTP service
docker compose up -d
```

The Compose service runs `http_mediator.py` on the internal Docker network at
`event-custom-data-code:3005`. It is not published to the host. The daily
systemd timer calls `run_daily.sh`, which overrides the Compose command with
`event-orgunit-custom-code.py` for the one-shot export.

### Direct Installation

```bash
# Install dependencies
pip install -r requirements.txt

# Copy environment template
cp .env.example .env
# Edit .env with your configuration

# Run the one-shot CLI/stdin mediator
echo '{"config": {"EVENTS_QUERY_PARAMS": "program=xxx&orgUnit=yyy"}}' | python3 event-orgunit-custom-code.py

# Run the long-running HTTP service
HTTP_HOST=0.0.0.0 HTTP_PORT=3005 python3 http_mediator.py
```

## Configuration

### Environment Variables

| Variable | Default | Description |
|----------|---------|-------------|
| `DHIS2_BASE_URL` | `https://165.211.23.6:5000` | DHIS2 server base URL |
| `OPENHIM_DHIS2_CHANNEL` | (empty) | OpenHIM channel path prefix |
| `ATTRIBUTE_CODE` | `code_bunec` | Org unit attribute code for custom code |
| `ATTRIBUTE_ID` | (empty) | Explicit attribute UID (optional) |
| `DHIS2_USER` | (empty) | DHIS2 username (Basic Auth) |
| `DHIS2_PASS` | (empty) | DHIS2 password (Basic Auth) |
| `DHIS2_PAT` | (empty) | DHIS2 Personal Access Token (Bearer) |
| `EVENTS_QUERY_PARAMS` | (required) | DHIS2 event query parameters |
| `EVENT_QUERY_DEFAULT` | (empty) | Default query parameters override |
| `MAPPING_CSV_PATH` | (empty) | OrgUnit CSV path; shipped `.env` uses `mappings/orgunit_mapping.csv` |
| `MAPPING_CSV_DELIMITER` | `,` | CSV delimiter |
| `MAPPING_CSV_UID_COL` | `orgUnit_uid` | CSV column for orgUnit UID |
| `MAPPING_CSV_CODE_COL` | `custom_code` | CSV column for custom code |
| `CEC_ATTRIBUTE_CODE` | `cec` | CEC attribute code |
| `CEC_ATTRIBUTE_ID` | (empty) | Explicit CEC attribute UID (optional) |
| `TRANSFORM_CEC` | `true` | Enable CEC transformation |
| `DATAELEMENT_MAPPING_CSV_PATH` | (empty) | CSV path (DataElement → SIGEC); shipped `.env` leaves it empty |
| `DATAELEMENT_MAPPING_CSV_DELIMITER` | `,` | CSV delimiter |
| `DATAELEMENT_MAPPING_DHIS2_COL` | `dhis2_id` | CSV column for DHIS2 data element ID |
| `DATAELEMENT_MAPPING_SIGEC_COL` | `sigec_id` | CSV column for SIGEC data element ID |
| `TRANSFORM_DATAELEMENTS` | `true` | Enable DataElement transformation |
| `OPTION_MAPPING_CSV_PATH` | (empty) | CSV path (Option → SIGEC); shipped `.env` leaves it empty |
| `OPTION_MAPPING_CSV_DELIMITER` | `,` | CSV delimiter |
| `OPTION_MAPPING_DHIS2_COL` | `dhis2_option_code` | CSV column for DHIS2 option code |
| `OPTION_MAPPING_SIGEC_COL` | `sigec_option_code` | CSV column for SIGEC option code |
| `TRANSFORM_OPTIONS` | `true` | Enable Option transformation |
| `SYNC_DB_PATH` | `sync_log.db` | SQLite sync log path |
| `SYNC_LOG_ROTATION_SIZE_MB` | `10` | Log rotation size in MB |
| `SYNC_LOG_RETENTION_DAYS` | `30` | Log retention in days |
| `SYNC_DUPLICATE_MODE` | `prompt` | Duplicate mode: prompt/skip/update/force |
| `HTTP_HOST` | `0.0.0.0` | HTTP adapter bind address |
| `HTTP_PORT` | `3005` | HTTP adapter port |
| `HTTP_MAX_BODY_BYTES` | `1048576` | Maximum HTTP request body size (1 MiB) |
| `TARGET_SYSTEM_NAME` | `SIGEC-BUNEC` | Target system name |
| `TARGET_SYSTEM_CHANNEL` | (empty) | OpenHIM channel for target routing |
| `SYNC_CONFIRMATION_MODE` | `dhis2_get` | dhis2_get or target_post |
| `TARGET_SYSTEM_URL` | (empty) | Target system URL (legacy mode) |
| `TARGET_SYSTEM_API_KEY` | (empty) | Target system API key |
| `TARGET_SYSTEM_USER` | (empty) | Target system username |
| `TARGET_SYSTEM_PASS` | (empty) | Target system password |
| `TARGET_SYSTEM_VERIFY_SSL` | `true` | Enable TLS verification |
| `TARGET_SYSTEM_ALLOW_INSECURE_SSL` | `false` | Allow insecure SSL (opt-in) |
| `TARGET_SYSTEM_ALLOW_PRIVATE_IPS` | `false` | Allow private IPs (opt-in) |

### CSV Mapping Files

All mapping files live in the `mappings/` directory.

#### OrgUnit Mapping (`mappings/orgunit_mapping.csv`)
```
orgunit_uid,custom_code
cfCqpzvsgXZ,BUNEC001
O6uvpzGd5pu,BUNEC002
```

#### DataElement Mapping (`mappings/dataelement_mapping.csv`)
The shipped file contains only the header. Populate it and set
`DATAELEMENT_MAPPING_CSV_PATH=mappings/dataelement_mapping.csv` to enable the
transformation.
```
dhis2_id,sigec_id,dhis2_name,sigec_name
de1,SIGEC_DE_001,Antenatal Care First Visit,PRENATAL_VISIT_1
de2,SIGEC_DE_002,Delivery,DELIVERY
```

#### Option Mapping (`mappings/option_mapping.csv`)
The shipped file contains only the header. Populate it and set
`OPTION_MAPPING_CSV_PATH=mappings/option_mapping.csv` to enable the
transformation.
```
dhis2_option_code,sigec_option_code
ANC1,SIGEC_ANC_1
DEL1,SIGEC_DEL_1
```

## Usage

### OpenHIM Mediator (stdin/stdout)

The mediator can still run as a one-shot stdin/stdout process:

```bash
echo '{"config": {"EVENTS_QUERY_PARAMS": "program=xxx&orgUnit=yyy"}}' | python3 event-orgunit-custom-code.py
```

### OpenHIM Mediator (HTTP)

Start the HTTP service:

```bash
docker compose --env-file .env up -d
```

The service listens on `event-custom-data-code:3005` inside `openhim-network`.
OpenHIM's channel URL pattern is `^/event-custom-data-code$`, and the mediator
route path is `/`. Direct calls to the container use `POST /` or
`POST /event-custom-data-code`.

```bash
curl -sS -X POST http://event-custom-data-code:3005/event-custom-data-code \
  -H 'Content-Type: application/json' \
  -d '{"config": {"EVENTS_QUERY_PARAMS": "program=xxx&orgUnit=yyy"}}'
```

Request bodies may be `{}`, `{"config": {...}}`, or a direct object of safe
override keys. HTTP clients may override only:

- `events_query_params`
- `event_query_default`
- `page_size` (`1`–`5000`)
- `transform_cec`
- `transform_dataelements`
- `transform_options`
- `sync_duplicate_mode` (`skip`, `update`, `force`; `prompt` is rejected)

Credentials, DHIS2/OpenHIM URLs, mapping paths, and the sync database path are
always server-controlled and cannot be overridden over HTTP. The HTTP adapter
defaults to `sync_duplicate_mode=skip` because prompt mode would block a request.

Health checks:

```bash
curl -sS http://event-custom-data-code:3005/health
# {"status": "ok", "service": "event-custom-data-code"}
```

HTTP results use these status codes: `200` success, `400` invalid request,
`404` unknown path, `405` unsupported method, `413` body too large, `422`
mapping configuration error, `502` upstream DHIS2 error, and `500` internal
error.

Requests are executed synchronously and serialized inside the HTTP process, so
a second POST waits for the current export to finish. Set the OpenHIM route and
client timeouts longer than the expected DHIS2 fetch, or use the daily batch
(`run_daily.sh`) for large exports.

The HTTP service does not send OpenHIM heartbeats. Registration makes the
mediator visible in the OpenHIM console, but the console may show it as offline
until a heartbeat sender is added.

### OpenFn Job

```json
{
  "state": {},
  "configuration": {
    "DHIS2_BASE_URL": "https://dhis2.example.com",
    "DHIS2_PAT": "your-pat-token",
    "EVENTS_QUERY_PARAMS": "program=xxx&orgUnit=yyy",
    "MAPPING_CSV_PATH": "mappings/orgunit_mapping.csv"
  }
}
```

### Systemd Timer (Daily Export)

```bash
# Install service and timer
sudo cp systemd/event-orgunit-custom-code.service /etc/systemd/system/
sudo cp systemd/event-orgunit-custom-code.timer /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl enable event-orgunit-custom-code.timer
sudo systemctl start event-orgunit-custom-code.timer
```

## Testing

```bash
# Install test dependencies
pip install -r requirements-test.txt

# Run all tests
python -m pytest tests/ -v

# Run with coverage
python -m pytest tests/ --cov=core --cov=adapters
```

## CI/CD

GitHub Actions pipeline (`.github/workflows/ci.yml`):

1. **Test**: Run pytest on Python 3.11, 3.12, 3.13
2. **Lint**: Run flake8 linting
3. **Build**: Build and push Docker image to GHCR
4. **Deploy**: Deploy to VPS via SSH (main branch only)

Required secrets:
- `VPS_HOST` — VPS hostname or IP
- `VPS_USER` — SSH username
- `VPS_SSH_KEY` — SSH private key

## File Structure

```
event-custom-data-code/
├── core/
│   ├── config.py          # Configuration
│   ├── dhis2_client.py    # DHIS2 API client
│   ├── mapping.py         # Mapping resolution
│   ├── transformer.py     # Event transformation
│   ├── sync_log.py        # Sync log management
│   └── target_client.py   # Target system client
├── adapters/
│   ├── openhim_adapter.py # OpenHIM CLI adapter and execution core
│   ├── http_adapter.py    # HTTP adapter and health endpoint
│   └── openfn_adapter.py  # OpenFn adapter
├── http_mediator.py       # Long-running HTTP entrypoint
├── mappings/
│   ├── orgunit_mapping.csv
│   ├── orgunit_mapping.csv.example
│   ├── dataelement_mapping.csv
│   ├── dataelement_mapping.csv.example
│   ├── option_mapping.csv
│   └── option_mapping.csv.example
├── docs/
│   ├── ARCHITECTURE.md
│   ├── DEPLOYMENT.md
│   └── openfn_state_schema.md
├── scripts/
│   └── verify_cec_attribute.py
├── systemd/
│   ├── event-orgunit-custom-code.service
│   └── event-orgunit-custom-code.timer
├── tests/
│   ├── conftest.py
│   ├── test_config.py
│   ├── test_dhis2_client.py
│   ├── test_mapping.py
│   ├── test_transformer.py
│   ├── test_adapters.py
│   └── test_http_adapter.py
├── .github/workflows/ci.yml
├── .dockerignore
├── Dockerfile
├── docker-compose.yml
├── deploy.sh
├── run_daily.sh
├── .env.example
├── .env.prod
└── README.md
```

## Security

- DHIS2 credentials support Basic Auth or PAT (Bearer token)
- PAT is recommended for automation
- SSRF protection with private IP blocklist (RFC1918, loopback, link-local)
- TLS verification enabled by default
- Insecure SSL and private IPs require explicit opt-in
- URL logging sanitizes userinfo component
- No secrets in logs
- `.dockerignore` keeps `.env` files and SQLite state out of the Docker build context
- HTTP clients cannot override credentials, URLs, mapping paths, or the sync DB path
- The HTTP adapter is exposed only on the internal `openhim-network`; review the OpenHIM channel `allow` roles before production use
- The HTTP adapter does not currently authenticate requests itself; protect it with OpenHIM channel roles and network isolation

## License

MIT License