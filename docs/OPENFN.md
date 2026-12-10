# OpenFn Integration — event-custom-data-code Mediator

This directory holds the OpenFn project that loads transformed events into
SIGEC. The design split is:

| Stage | Owner | How |
|-------|-------|-----|
| Trigger | OpenFn | cron + webhook triggers |
| Extract + Transform | Mediator | `POST /event-custom-data-code?dry_run=true` (cursor paged) |
| Load | OpenFn | `sigec-api` channel, upsert on `source_ref` |
| Mapping updates | OpenFn (optional) | `PUT /admin/mappings/{type}` (admin bearer token) |

**OpenFn never edits the mediator Python.** All Python changes go
`Git → CI → Docker deploy`. OpenFn edits jobs/credentials in Lightning and
they sync back to Git via Lightning's GitHub sync.

## Source of truth

The mediator repository is the source of truth for:
- Mapping CSVs (`mappings/*.csv`)
- Mediator Python (`core/`, `adapters/`)
- Mediator config (`event-orgunit-custom-code-mediator.json`)

OpenFn jobs and credentials live here and are deployed via `openfn deploy`.

## The mediator / OpenFn split

The mediator exposes:
- `POST /event-custom-data-code?dry_run=true&page_size=N&cursor=C` — returns
  one page of transformed events with `next_cursor` (capped at 1000, default 500).
  `dry_run=true` means `deliver=false`: events are transformed but NOT delivered
  by the mediator. OpenFn loads them.
- `GET /version` — git SHA, build date, per-mapping-file sha256.
- `GET /health` — heartbeat (OpenHIM uses this to show the mediator online).
- `GET /runs/{id}` — structured run status.
- `PUT /admin/mappings/{type}` — replace a mapping (admin bearer token + audit).
- `POST /admin/reload` — reload config + mappings without restart.

Every transformed event carries `source_ref = event:{eventUID}` for idempotent
upsert in SIGEC. `X-Correlation-ID` is propagated end-to-end and returned in
response headers.

## Jobs

| Job | Purpose |
|-----|---------|
| `extract-transform.js` | Calls the mediator `?dry_run=true` with cursor paging; emits one page per run. |
| `load-sigec.js` | Batches events (500) and upserts to SIGEC with `X-Correlation-ID`. |
| `sync-mappings.js` | Pushes a mapping CSV to `PUT /admin/mappings/{type}`. |
| `healthcheck.js` | Polls `/health` and `/version`; fails the run if unhealthy. |

### Paging loop

`extract-transform` returns `nextCursor`. OpenFn re-triggers the workflow with
that cursor until `done` is true. Each page is handed to `load-sigec`, which
upserts in batches of 500. This keeps each HTTP call short and avoids mediator
timeouts.

### Idempotency

The mediator sets `source_ref = event:{eventUID}` on every event. SIGEC upserts
on `source_ref`, so re-running a page or the whole export is safe (no
duplicates). The mediator's SQLite sync log is only a local optimization.

## Credentials (OpenFn Lightning)

Create these credentials in OpenFn Lightning (never commit secrets to Git):

| Credential | Fields | Notes |
|------------|--------|-------|
| `mediatorHttp` | `baseUrl`, `adminToken` | `baseUrl` = mediator OpenHIM route; `adminToken` = `ADMIN_BEARER_TOKEN` |
| `sigecApi` | `baseUrl`, `apiKey` | SIGEC base URL + API key |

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

Every request forwards `X-Correlation-ID`. The mediator generates one when
absent and returns it in response headers. OpenFn echoes it through to SIGEC so
a single export is traceable end-to-end.
