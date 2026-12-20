/**
 * OpenFN job: transform-events
 *
 * Transforms fetched DHIS2 events via the bundled Python bridge
 * (openfn/python/transformer.py):
 *   - Replace orgUnit UID with custom code (attrMap)
 *   - Attach CEC value (cecMap)
 *   - Replace dataElement IDs with SIGEC IDs (dataelementMap)
 *   - Replace option values with SIGEC option codes (optionMap)
 *
 * Then adds source_ref = event:{eventUID} to each event for idempotent
 * SIGEC upsert in load-sigec.
 *
 * This replaces the mediator's core/transformer.py + source_ref assignment
 * called inside execute_mediator().
 *
 * Input state:
 *   events           - raw DHIS2 events (from fetch-dhis2-events)
 *   attrMap          - orgUnit -> custom code map (from resolve-mappings)
 *   cecMap           - orgUnit -> CEC value map
 *   dataelementMap   - dataElement UID -> SIGEC ID map
 *   optionMap        - option code -> SIGEC option code map
 *   configuration    - OpenFN job configuration (transform flags)
 *   cursor           - cursor token for paging
 *   pageSize         - page size
 *   correlationId
 *
 * Output state:
 *   events           - transformed events with source_ref
 *   nextCursor       - cursor for next page (null when done)
 *   pageInfo         - { offset, pageSize, total }
 *   done             - true when no more pages
 *   correlationId
 *   metadata         - transform statistics (replacedCount, cecReplacedCount, etc.)
 */

const { runPython } = require('@openfn/language-python');

module.exports = async function (state) {
  const events = state.events || [];
  const configuration = state.configuration || {};
  const cursor = state.cursor || '';
  const pageSize = state.pageSize || 500;
  const correlationId = state.correlationId;

  const attrMap = state.attrMap || {};
  const cecMap = state.cecMap || {};
  const dataelementMap = state.dataelementMap || {};
  const optionMap = state.optionMap || {};

  // Call Python transformer.transform_all() via the bridge
  let result;
  try {
    result = await runPython({
      module: 'openfn/python/transformer.py',
      function: 'transform_all',
      args: [
        events,
        configuration,
        attrMap,
        cecMap,
        dataelementMap,
        optionMap,
      ],
    });
  } catch (err) {
    throw new Error(`Transform failed: ${err.message}`);
  }

  const transformedEvents = result.events || [];
  const metadata = result.metadata || {};

  // Add source_ref for idempotent SIGEC upsert (JS side)
  const enriched = transformedEvents.map((e) => ({
    ...e,
    source_ref: `event:${e.event}`,
  }));

  // Cursor-based paging: each page returns nextCursor for OpenFN to loop
  const offset = cursor ? parseCursor(cursor) : 0;
  const page = enriched.slice(offset, offset + pageSize);
  const nextOffset = offset + page.length;
  const nextCursor = nextOffset < enriched.length ? encodeCursor(nextOffset) : null;

  return {
    ...state,
    events: page,
    nextCursor,
    pageInfo: {
      offset,
      pageSize: page.length,
      total: enriched.length,
    },
    done: !nextCursor,
    correlationId,
    metadata,
  };
};

function parseCursor(cursor) {
  try {
    const payload = JSON.parse(Buffer.from(cursor, 'base64').toString('utf-8'));
    return payload.offset || 0;
  } catch (e) {
    return 0;
  }
}

function encodeCursor(offset) {
  const payload = JSON.stringify({ offset });
  return Buffer.from(payload).toString('base64').replace(/=+$/, '');
}
