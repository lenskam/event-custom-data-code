# OpenFn project — event-custom-data-code

OpenFn jobs that load transformed mediator events into SIGEC.

## Structure

```
openfn/
├── project.yaml          # workflows, triggers, credentials
├── jobs/
│   ├── extract-transform.js   # mediator ?dry_run=true cursor paging
│   ├── load-sigec.js          # batched upsert to SIGEC
│   ├── sync-mappings.js       # PUT /admin/mappings/{type}
│   └── healthcheck.js         # /health + /version
└── README.md
```

## Companion doc

See `docs/OPENFN.md` for the full integration guide: job descriptions,
credential setup, paging loop, idempotency (`source_ref`), correlation ID, and
deployment.

## Split of responsibility

- **Mediator (this repo, Python):** Extract + Transform. Exposes `?dry_run=true`,
  `/version`, `/health`, `/admin/*`.
- **OpenFn (this folder, JS):** Load to SIGEC via `sigec-api`. Never edits mediator Python.

Python changes → Git → CI → Docker deploy. OpenFn edits → Lightning → GitHub sync → Git.
