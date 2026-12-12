# API Reference

The mediator exposes an HTTP API on port 3005 (inside `openhim-network`) for
OpenHIM channel routing and external clients. Endpoints are served by
`adapters/http_adapter.py`.

## Base URL

```
http://event-custom-data-code:3005
```

The service is reachable only from the `openhim-network` Docker network and via
the OpenHIM channel; it is not published to the host.

## Endpoints

| Method | Path | Description | Auth |
|--------|------|-------------|------|
| `GET` | `/` | Health check | None |
| `GET` | `/health` | Health check (Docker / OpenHIM) | None |
| `GET` | `/healthz` | Health check alias | None |
| `GET` | `/version` | Version info (git SHA, build date, mapping hashes) | None |
| `GET` | `/metrics` | Prometheus text-format metrics (sync stats from `sync_log.db`) | None |
| `GET` | `/runs/{id}` | Get a sync run record by ID | Bearer token (admin) |
| `POST` | `/` | Execute the mediator (Extract + Transform) | None |
| `POST` | `/event-custom-data-code` | Execute the mediator (OpenHIM channel route) | None |
| `POST` | `/admin/reload` | Reload configuration and write audit entry | Bearer token (admin) |
| `PUT` | `/admin/mappings/{type}` | Upload/validate a mapping CSV version | Bearer token (admin) |
| `GET` | `/admin/mappings/{type}` | Get active mapping version | Bearer token (admin) |

`{type}` is one of: `orgunit`, `dataelement`, `option`.

## GET /health

Returns the service health status.

**Response:**
```json
{
  "status": "ok",
  "service": "event-custom-data-code"
}
```

**Status:** `200 OK`

## GET /version

Returns version information for the mediator.

**Response:**
```json
{
  "git_sha": "abc123def456",
  "build_date": "2026-12-10T00:00:00+00:00",
  "mapping_hashes": {
    "orgunit_mapping.csv": "sha256hash..."
  }
}
```

**Status:** `200 OK`

## GET /metrics (L4 Monitoring)

Returns Prometheus text exposition format metrics. Scraped by Prometheus every
15 seconds.

**Metrics:**

| Metric | Type | Labels | Description |
|--------|------|--------|-------------|
| `mediator_up` | gauge | — | Mediator is operational (`1`) |
| `mediator_uptime_seconds` | counter | — | Process uptime since start |
| `db_size_bytes` | gauge | — | Size of `sync_log.db` in bytes |
| `sync_runs_total` | counter | `status="completed\|failed"` | Total runs by status |
| `sync_events_fetched_total` | counter | — | Events fetched in last completed run |
| `sync_events_transformed_total` | counter | — | Events transformed in last completed run |
| `sync_events_sent_total` | counter | — | Events sent/synced in last completed run |
| `sync_events_skipped_total` | counter | — | Events skipped in last completed run |
| `sync_events_errors_total` | counter | — | Events in error in last completed run |
| `sync_last_run_timestamp` | gauge | — | Unix timestamp of last completed run |
| `sync_duration_seconds` | gauge | — | Duration of last completed run (seconds) |

**Response:** `200 OK`, `Content-Type: text/plain; version=0.0.4; charset=utf-8`

**Error:** `500` if `sync_log.db` is unreadable.

## POST /event-custom-data-code

Execute the mediator: fetch events from DHIS2, transform orgUnit UIDs to custom
codes, attach CEC values, transform DataElement/Option codes, and log sync
results to SQLite.

**Request body (one of):**

```json
{}
```

```json
{
  "config": {
    "events_query_params": "orgUnit=cfCqpzvsgXZ&orgUnitMode=DESCENDENTS&programStage=k0wtavEb314",
    "page_size": 1000,
    "transform_cec": true,
    "transform_dataelements": true,
    "transform_options": true,
    "sync_duplicate_mode": "skip"
  }
}
```

Or safe override keys directly (without `config` wrapper):

```json
{
  "events_query_params": "program=xxx&orgUnit=yyy",
  "page_size": 500
}
```

**Allowed override keys:**
`events_query_params`, `event_query_default`, `page_size`, `transform_cec`,
`transform_dataelements`, `transform_options`, `sync_duplicate_mode`,
`validate_input`, `validate_output`, `validation_strict`,
`validation_rules_path`, `mapping_db_url`, `mapping_db_query_*`,
`mapping_db_*_col`, `program_stages`, `correlation_id`.

Credentials, URLs, mapping paths, and the sync DB path are **server-controlled**
and cannot be overridden over HTTP.

**Query parameters:**
- `dry_run=true` — Transform only, do not deliver to target system.
- `cursor=<value>` — Paging cursor for paginated event responses.

**Response (200):**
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
    "syncConfirmationMode": "dhis2_get",
    "targetSystemChannel": "/sigec-bunec-events"
  }
}
```

**Status codes:**
- `200` — Success
- `400` — Invalid request
- `404` — Unknown path
- `405` — Method not allowed
- `413` — Body too large (>1 MiB)
- `422` — Mapping configuration error
- `502` — Upstream DHIS2 error
- `500` — Internal error

## GET /runs/{id}

Get a sync run record from `sync_log.db`. Requires admin bearer token.

**Response (200):**
```json
{
  "id": "run-123",
  "status": "completed",
  "created_at": "2026-12-10T10:00:00+00:00",
  "completed_at": "2026-12-10T10:00:15+00:00",
  "fetched_count": 100,
  "transformed_count": 95,
  "sent_count": 90,
  "skipped_count": 5,
  "error_count": 0,
  "duration_ms": 1500,
  "result_payload": { "fetched": 100, "transformed": 95 },
  "mapping_version": null,
  "correlation_id": null
}
```

**Status:** `200 OK` or `404` if not found.

## Admin Endpoints (/admin/*)

Require a valid Bearer token (`Authorization: Bearer <token>`).

### POST /admin/reload
Reload configuration. Writes an audit entry.

**Response:** `{"status": "reloaded"}` (200)

### PUT /admin/mappings/{type}
Upload and validate a mapping CSV version. Writes an audit entry.

**Request:**
```json
{
  "content": "orgunit_uid,custom_code\ncfCqpzvsgXZ,BUNEC001\n"
}
```

**Response:** `{"version_id": "orgunit_20261210_120000_abc123", "mapping_type": "orgunit"}` (200)

### GET /admin/mappings/{type}
Get the active mapping version for a type.

**Response:** Mapping version object (200) or `{"error": "No active mapping version"}` (404).

## Error Responses

All errors return JSON:

```json
{
  "error": "Invalid request",
  "message": "Request body must be a JSON object"
}
```

| Status | Meaning |
|--------|---------|
| 400 | Invalid request / validation error |
| 404 | Unknown path or run not found |
| 405 | Method not allowed |
| 413 | Request body too large |
| 422 | Mapping configuration error |
| 502 | Upstream DHIS2 error |
| 500 | Internal error |

## Authentication

Admin endpoints require a Bearer token:

```bash
curl -s -H "Authorization: Bearer <admin-token>" \
  http://event-custom-data-code:3005/admin/mappings/orgunit
```

The token is validated by `core.admin_auth.validate_bearer_token`.

## Correlation ID

Every POST request generates or accepts an `X-Correlation-ID` header, echoed in
the response headers. This enables tracing a request through the mediator and
OpenHIM channel.

```bash
curl -s -X POST http://event-custom-data-code:3005/event-custom-data-code \
  -H 'Content-Type: application/json' \
  -H 'X-Correlation-ID: my-request-123' \
  -d '{}'
```
