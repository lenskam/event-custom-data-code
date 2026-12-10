# OpenHIM channel configuration

Config files for wiring the `event-custom-data-code` mediator into OpenHIM and
routing the transformed events to SIGEC BUNEC.

| File | Purpose |
|---|---|
| `channel-event-custom-data-code.json` | Client-facing channel. Matches `^/event-custom-data-code$` and forwards to the mediator container at `event-custom-data-code:3005`. |
| `channel-sigec-bunec-events.json` | Downstream channel. Matches `^/sigec-bunec-events$` and forwards to SIGEC BUNEC. Host/port/path are placeholders substituted at apply time. |
| `apply-channels.sh` | Applies the mediator endpoint fix and both channels to a live OpenHIM. Idempotent. |

## Verified network layout

Checked directly against the live servers (2026-12-09):

| Endpoint | What it is | Status |
|---|---|---|
| `165.211.23.6:8080` (HTTPS) | OpenHIM - admin API and channel endpoints | admin creds return 200 |
| `165.211.23.6:5001` (HTTP) | Apache Tomcat fronting both webapps | Tomcat's default 401/404 HTML error pages |
| `:5001/dhis2-api/tracker/events` | DHIS2 tracker API | **200** with the `bunec-test` credentials - real event payloads |
| `:5001/sigec-bunec-events` | SIGEC BUNEC webapp | **401** - the DHIS2 credentials are rejected; SIGEC has its own realm |

Two things follow from this:

- `:5001/dhis2-api/*` is a **path rewrite** onto DHIS2's `/api/*` root. That is why
  `/dhis2-api/tracker/events` returns data while `/dhis2-api/api/me` returns 404 -
  the latter maps to `/api/api/me`. The mediator's existing
  `DHIS2_BASE_URL=http://165.211.23.6:5001` + `OPENHIM_DHIS2_CHANNEL=/dhis2-api`
  produces exactly the working URL.
- `:5001` is plain HTTP, so the downstream channel route must use `"secured": false`.
  `route.secured = true` would make OpenHIM attempt TLS against a cleartext port.

Port 5000 (the previous gateway, per git history) is dead - connections are refused.

## Applying

```bash
cd openhim
SIGEC_PORT=<port> SIGEC_PATH=<path> ./apply-channels.sh --env-file ../.env
```

`SIGEC_HOST` defaults to the OpenHIM host (SIGEC BUNEC runs on the same server).
`SIGEC_USER` / `SIGEC_PASS` set basic auth on the downstream route; `SIGEC_SECURED=false`
switches it to plain HTTP.

The script makes three changes:

1. **Re-registers the mediator at a higher version.** OpenHIM has no
   `PUT /mediators/:id`. `POST /mediators` upserts, but only applies the update
   when the posted version is semver-greater than the stored one
   (`openhim-core-js src/api/mediators.js`: `semver.gt(mediator.version, existing.version)`).
   Re-posting the same version is a **silent no-op** - which is why the endpoint
   stayed on port `3000` after the port was changed to `3005`, and why
   `deploy.sh --register` never fixed it either. The mediator version in
   `event-orgunit-custom-code-mediator.json` has been bumped to `1.0.1` so the
   update actually applies. **Bump it again for any future mediator change.**
2. **Creates/updates the `event-custom-data-code` channel**, which did not exist.
   Without it, nothing could reach the mediator through OpenHIM.
3. **Creates/updates the `sigec-bunec-events` channel**, the downstream target.

### Preview before applying

```bash
./apply-channels.sh --env-file ../.env --dry-run
```

Reads the current OpenHIM state, prints exactly what would be created or
updated, and changes nothing.

### The SIGEC route needs its own credentials

The SIGEC webapp rejected the DHIS2 credentials during verification, so it has
its own realm. Set `SIGEC_USER` and `SIGEC_PASS` in `.env` before applying, or
the downstream route will 401 on every delivery. Without them the script warns
and still creates the route, so it is not a silent failure.


## What OpenHIM does and does not do here

Verified against openhim-core-js (`src/middleware/router.js`, `src/model/channels.js`):

- Every route is sent the **original client request body** (`router.js:644`).
- The **primary route's response** is what OpenHIM returns to the caller.
- **Non-primary route responses are only stored**, never returned.
- `route.path` wins over `route.pathTransform`; `pathTransform` is a said-like
  expression applied to the incoming path.
- OpenHIM 8.x has **no channel transform scripts** - the `channels` model has no
  `transform` field, so there is no way to rewrite the body between the mediator
  and the downstream route.

### The consequence

`TARGET_SYSTEM_CHANNEL` does **not** cause OpenHIM to route anything. In the
codebase it is only written into the response metadata:

```
core/config.py:157                        reads TARGET_SYSTEM_CHANNEL from the env
adapters/openhim_adapter.py:227-229       sets result['metadata']['targetSystemChannel']
```

OpenHIM does not read a metadata field to decide routing. So the events reach
the caller of the channel, and stop there. Something must forward them to
`/sigec-bunec-events`.

### Three ways to close the gap

**A. Make the mediator forward the events (recommended).**

The mediator POSTs `result['events']` to the downstream channel and the sync
log records the real delivery status. `core/target_client.py` already exists
for this purpose - it has SSRF protection, TLS verification and API-key/basic
auth support - but is currently dead code, and `sync_confirmation_mode=target_post`
never actually POSTs (it only marks the event failed).

This is also the only option that makes the sync log truthful. In the default
`dhis2_get` mode an event is marked `synced` as soon as **DHIS2's GET returns
200**, which says nothing about whether SIGEC received it.

**B. Use an OpenFn job.**

OpenHIM's OpenFn integration runs a job in the OpenHIM worker. The job can call
the mediator and POST the result to `/sigec-bunec-events`. `adapters/openfn_adapter.py`
and `openfn-job.example.yml` already exist.

**C. Have the caller forward the response.**

The client that POSTs to `/event-custom-data-code` receives the events and is
responsible for delivering them. No automation.

## After applying

Set the channel path in the mediator's environment so the response metadata
advertises the destination:

```
TARGET_SYSTEM_CHANNEL=/sigec-bunec-events
```

This is documentation only, until option A or B above is implemented.

## Security notes

- Both channels restrict `allow` to specific OpenHIM client IDs rather than
  `["*"]`, which is what the mediator's `defaultChannelConfig` currently uses.
- The mediator's HTTP endpoint has no authentication of its own. It is reachable
  only from the `openhim-network` docker network and via the OpenHIM channel,
  whose `allow` list is the only gate. Keep the container off the host network.
- The daily batch job calls the mediator container directly and bypasses
  OpenHIM entirely, so it is not subject to the channel `allow` list.
