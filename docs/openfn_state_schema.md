# OpenFn State Schema Design — Phase 7.1 Spike
#
# This document defines the state structure for the OpenFn adapter
# (adapters/openfn_adapter.py). It is a design artifact for discussion
# before implementation.

# =====================================================================
# State Structure (written to / read from OPENFN_STATE_PATH)
# =====================================================================

# JSON schema:
{
  "lastSync": "2026-01-15T02:00:00Z",   # ISO 8601 UTC timestamp of last successful sync
  "lastEventId": "evt_12345",            # DHIS2 event UID of last processed event
  "cursor": "2026-01-15T02:00:00Z",      # Cursor for incremental queries (updatedAfter)
  "orgUnit": "cfCqpzvsgXZ",              # Root orgUnit for the sync scope
  "programStage": "k0wtavEb314",         # Program stage being synced
  "totalSynced": 1235,                   # Cumulative count of synced events
  "totalSkipped": 5,                     # Cumulative count of skipped duplicates
  "totalFailed": 2,                      # Cumulative count of failed events
  "lastRun": "2026-01-15T02:00:00Z",     # Timestamp of last adapter run
  "lastRunStatus": "success",            # success | partial | failure
  "version": 1                           # State schema version (for migrations)
}

# =====================================================================
# State Lifecycle
# =====================================================================

# 1. On startup: Read state file from OPENFN_STATE_PATH (default: state.json)
#    - If file doesn't exist: create with empty/default state
#    - If file exists but schema version < current: migrate

# 2. During sync:
#    - Query DHIS2 with updatedAfter=cursor to get events changed since last sync
#    - Process each event (transform, dedup, route)
#    - Update cursor to the latest updatedAt seen

# 3. On completion:
#    - Write updated state back to OPENFN_STATE_PATH
#    - Include run statistics and status

# =====================================================================
# Incremental Sync Query Parameters
# =====================================================================

# DHIS2 API query using the cursor:
# GET /api/tracker/events?
#   programStage=<PROGRAM_STAGE>
#   orgUnit=<ORG_UNIT>
#   orgUnitMode=DESCENDENTS
#   updatedAfter=<cursor>
#   fields=event,orgUnit,program,programStage,dataValues,status,updatedAt
#   pageSize=1000

# The updatedAfter filter ensures only events modified since the last
# successful sync are fetched, avoiding re-processing of unchanged events.

# =====================================================================
# State File Location
# =====================================================================

# Default: state.json in the mediator working directory
# Configurable via: OPENFN_STATE_PATH environment variable
