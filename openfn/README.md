# OpenFn project — event-custom-data-code (Approach B: Python bridge)

OpenFn jobs that own **Extract + Transform + Load**: fetch tracker events from
DHIS2, resolve mapping CSVs/attributes, transform events (orgUnit→code, CEC,
dataElement, options), add `source_ref`, and upsert to SIGEC — all via a bundled
Python bridge (`openfn/python/`) called from OpenFN jobs.

The mediator retains only **OpenHIM registration, channels, config defaults, and
a `/health` + `/version` heartbeat**.

## Structure

```
openfn/
├── project.yaml          # workflows, triggers, credentials
├── jobs/
│   ├── fetch-dhis2-events.js   # DHIS2 fetch via Python bridge
│   ├── resolve-mappings.js     # CSV/DB/DHIS2 mapping resolution via Python bridge
│   ├── transform-events.js     # transform + source_ref via Python bridge
│   ├── load-sigec.js           # batched upsert to SIGEC (unchanged)
│   └── sync-mappings.js        # PUT /admin/mappings/{type} (unchanged)
│   └── healthcheck.js          # /health + /version (unchanged)
├── python/
│   ├── __init__.py         # package exports
│   ├── config.py           # read_config, validate_config, load_dotenv
│   ├── dhis2_client.py     # DHIS2Client (Basic Auth + PAT)
│   ├── mapping.py          # resolve_attribute_map, resolve_cec_map, resolve_dataelement_map, resolve_option_map
│   ├── db_mapping.py       # DBMappingResolver (SQLAlchemy-backed DB mapping)
│   └── transformer.py      # transform_events, transform_data_values, transform_all
├── mappings/               # mapping CSVs consumed by the Python bridge
│   ├── orgunit_mapping.csv
│   ├── dataelement_mapping.csv
│   └── option_mapping.csv
└── README.md
```

## Companion doc

See `docs/OPENFN.md` for the full integration guide: job descriptions,
credential setup, paging loop, idempotency (`source_ref`), correlation ID, and
deployment.

## Split of responsibility (Approach B)

| Stage | Owner | How |
|-------|-------|-----|
| **Trigger** | OpenFn | cron (`0 2 * * *`) + webhook (`/webhook/extract-transform`) |
| **Extract** | OpenFn (Python bridge) | `fetch-dhis2-events.js` → `DHIS2Client.get('tracker/events')` |
| **Mapping resolution** | OpenFn (Python bridge) | `resolve-mappings.js` → CSV > DB > DHIS2 attribute |
| **Transform** | OpenFn (Python bridge) | `transform-events.js` → `transformer.transform_all()` + `source_ref` |
| **Load** | OpenFn | `load-sigec.js` → `sigec-api` upsert on `source_ref`, batches of 500 |
| **Registration + config** | Mediator | `event-orgunit-custom-code-mediator.json`, `/health`, `/version` |

OpenFn never edits the mediator Python. Python changes → Git → CI → Docker deploy.
OpenFn job/config changes → Lightning → GitHub sync → Git.

## Python bridge (`@openfn/language-python`)

Each OpenFN job invokes the bundled Python modules via `@openfn/language-python`'s
`runPython()`. The exact adaptor API shape (module path resolution, argument
serialization, return-value handling) must be confirmed against your OpenFN
Lightning installation. The job stubs assume a pattern like:

```js
const { runPython } = require('@openfn/language-python');
const result = await runPython({
  module: 'openfn/python/dhis2_client.py',
  function: 'DHIS2Client.from_config',
  args: [configuration],
});
```

If `@openfn/language-python` is not available in your environment, the Python
modules can alternatively be invoked via a shell adaptor (`python3 -c ...`) or
packaged as a small CLI called from OpenFN jobs.

## Credentials (OpenFn Lightning)

| Credential | Fields | Notes |
|------------|--------|-------|
| `mediatorHttp` | `baseUrl`, `adminToken` | For `/health` + `/version` healthcheck only |
| `sigecApi` | `baseUrl`, `apiKey` | SIGEC base URL + API key |
| DHIS2 config | passed via job `state.configuration` | `dhis2_base_url`, `dhis2_pat` (or `dhis2_user`/`dhis2_pass`), mapping paths, transform flags |

## Workflow triggers

- `daily-cron`: runs `extract-transform-load` daily at 02:00.
- `webhook`: `POST /webhook/extract-transform` triggers `extract-transform-load` on demand.

## Paging loop

`transform-events` returns `nextCursor`. OpenFn re-triggers the workflow with
that cursor until `done` is true. Each page is handed to `load-sigec`, which
upserts in batches of 500.

## Idempotency

Each transformed event carries `source_ref = event:{eventUID}` (added by
`transform-events`). SIGEC upserts on `source_ref`, so re-running a page or the
whole export is safe (no duplicates).

## Correlation ID

`X-Correlation-ID` is forwarded end-to-end: auto-generated if absent, echoed
through to SIGEC so a single export is traceable.

## Deployment

```bash
# Deploy the OpenFn project to Lightning
openfn deploy

# Import the project YAML
openfn import openfn/project.yaml
```

Enable GitHub sync in Lightning so UI edits to jobs/credentials are written back
to Git (prevents drift between the OpenFn project and this repository).

## Known limitation

`@openfn/language-python` may not be a first-party OpenFN adaptor. Verify it is
installed and supported in your OpenFN Lightning instance before deploying. If
not, the Python bridge modules can be invoked via a shell adaptor or a custom
OpenFN worker.
