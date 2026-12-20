# OpenFn Integration — event-custom-data-code Mediator (Approach B: Python bridge)

This directory holds the OpenFn project that owns **Extract + Transform + Load**
for the event-custom-data-code mediator. The mediator retains only **OpenHIM
registration, channels, config defaults, and a `/health` + `/version` heartbeat**.

## Design split

| Stage | Owner | How |
|-------|-------|-----|
| **Trigger** | OpenFn | cron + webhook triggers |
| **Extract** | OpenFn (Python bridge) | `fetch-dhis2-events.js` → `DHIS2Client.get('tracker/events')` |
| **Mapping resolution** | OpenFn (Python bridge) | `resolve-mappings.js` → CSV > DB > DHIS2 attribute |
| **Transform** | OpenFn (Python bridge) | `transform-events.js` → `transformer.transform_all()` + `source_ref` |
| **Load** | OpenFn | `sigec-api` channel, batched upsert on `source_ref` |
| **Mapping updates** | OpenFn (optional) | `PUT /admin/mappings/{type}` (admin bearer token) |
| **Registration + config** | Mediator | `event-orgunit-custom-code-mediator.json` only |

**OpenFn never edits the mediator Python.** All Python changes go
`Git → CI → Docker deploy`. OpenFn edits jobs/credentials in Lightning and
they sync back to Git via Lightning's GitHub sync.

## Source of truth

The mediator repository is the source of truth for:
- OpenHIM registration (`event-orgunit-custom-code-mediator.json`)
- Mediator config defaults/defs (in mediator.json)
- `/health` + `/version` heartbeat

OpenFn is the source of truth for:
- Mapping CSVs (`openfn/mappings/*.csv`)
- Python bridge modules (`openfn/python/*.py`)
- OpenFn jobs (`openfn/jobs/*.js`)
- OpenFn workflow (`openfn/project.yaml`)

OpenFn jobs and credentials live here and are deployed via `openfn deploy`.

## The mediator / OpenFn split

The mediator exposes:
- `GET /version` — git SHA, build date, per-mapping-file sha256.
- `GET /health` — heartbeat (OpenHIM uses this to show the mediator online).
- `GET /runs/{id}` — structured run status (SQLite sync log).
- `PUT /admin/mappings/{type}` — replace a mapping (admin bearer token + audit).
- `POST /admin/reload` — reload config + mappings without restart.

The mediator no longer exposes `POST /event-custom-data-code?dry_run=true`.
OpenFn fetches events from DHIS2 directly via the Python bridge.

Every transformed event carries `source_ref = event:{eventUID}` for idempotent
upsert in SIGEC. `X-Correlation-ID` is propagated end-to-end and returned in
response headers.

## Jobs

| Job | Purpose |
|-----|---------|
| `fetch-dhis2-events.js` | Fetches tracker events from DHIS2 via Python bridge; emits one page per run. |
| `resolve-mappings.js` | Resolves orgUnit/CEC/dataElement/option mapping maps via Python bridge. |
| `transform-events.js` | Transforms events (orgUnit→code, CEC, dataElement, options) via Python bridge; adds `source_ref`; cursor paging. |
| `load-sigec.js` | Batches events (500) and upserts to SIGEC with `X-Correlation-ID`. |
| `sync-mappings.js` | Pushes a mapping CSV to `PUT /admin/mappings/{type}`. |
| `healthcheck.js` | Polls `/health` and `/version`; fails the run if unhealthy. |

### Paging loop

`transform-events` returns `nextCursor`. OpenFn re-triggers the workflow with
that cursor until `done` is true. Each page is handed to `load-sigec`, which
upserts in batches of 500. This keeps each HTTP call short and avoids mediator
timeouts.

### Idempotency

The transform job sets `source_ref = event:{eventUID}` on every event. SIGEC upserts
on `source_ref`, so re-running a page or the whole export is safe (no
duplicates). The mediator's SQLite sync log is only a local optimization.

## Credentials (OpenFn Lightning)

Create these credentials in OpenFn Lightning (never commit secrets to Git):

| Credential | Fields | Notes |
|------------|--------|-------|
| `mediatorHttp` | `baseUrl`, `adminToken` | `baseUrl` = mediator OpenHIM route; `adminToken` = `ADMIN_BEARER_TOKEN` (healthcheck only) |
| `sigecApi` | `baseUrl`, `apiKey` | SIGEC base URL + API key |

DHIS2 credentials (`dhis2_base_url`, `dhis2_pat` or `dhis2_user`/`dhis2_pass`)
and transform flags are passed via job `state.configuration`, not as a
Lightning credential.

## Project deployment

```bash
# Deploy the OpenFn project to Lightning
openfn deploy

# Import the project YAML
openfn import openfn/project.yaml
```

Enable GitHub sync in Lightning so UI edits to jobs/credentials are written back
to Git (prevents drift between the OpenFn project and this repository).

## Workflow triggers

- `daily-cron`: runs `extract-transform-load` daily at 02:00.
- `webhook`: `POST /webhook/extract-transform` triggers `extract-transform-load` on demand.

## Retry policy

Disable auto-retry on the `sigec-api` and mediator HTTP channels; OpenFn owns
retries on timeouts and 5xx only (never on 4xx). Set channel timeouts above the
longest expected batch.

## Correlation ID

Every request forwards `X-Correlation-ID`. Auto-generated if absent. OpenFn
echoes it through to SIGEC so a single export is traceable end-to-end.

## Python bridge (`@openfn/language-python`)

The bundled Python modules in `openfn/python/` are invoked from OpenFN jobs via
`@openfn/language-python`'s `runPython()`. Verify the adaptor is installed and
supported in your OpenFn Lightning instance before deploying. If unavailable,
the Python modules can be invoked via a shell adaptor or custom OpenFN worker.
