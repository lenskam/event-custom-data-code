/**
 * OpenFN job: fetch-dhis2-events
 *
 * Fetches tracker events from DHIS2 via the bundled Python bridge
 * (openfn/python/dhis2_client.py). This replaces the mediator's
 * POST /event-custom-data-code endpoint for the Extract step.
 *
 * OpenFN owns paging: this job returns one page of events per run, and the
 * workflow re-triggers with nextCursor until done is true.
 *
 * Input state:
 *   configuration    - OpenFN job configuration (DHIS2 creds, query params, page size)
 *   cursor           - cursor token for paging (empty = first page)
 *   pageSize         - page size (default 500, max 1000)
 *   correlationId    - X-Correlation-ID to forward (auto-generated if absent)
 *
 * Output state:
 *   events           - raw DHIS2 events for this page (untransformed)
 *   fetchedCount     - number of events fetched
 *   cursor           - echoed back for the next page
 *   correlationId
 *   nextCursor       - null (paging handled by the transform step's pageInfo)
 *   pageInfo         - { offset, pageSize, total }
 *
 * Notes:
 *   The Python bridge function DHIS2Client.get('tracker/events', params) is
 *   invoked via @openfn/language-python. The exact adaptor API shape must be
 *   confirmed against your OpenFN Lightning installation (see openfn/README.md).
 */

const { runPython } = require('@openfn/language-python');
const { randomUUID } = require('crypto');

module.exports = async function (state) {
  const configuration = state.configuration || {};
  const cursor = state.cursor || '';
  const pageSize = state.pageSize || 500;
  const correlationId = state.correlationId || randomUUID();

  // Build DHIS2 query params from configuration
  const queryParams = configuration.event_query_default || configuration.events_query_params || '';
  const programStages = configuration.program_stages || [];

  // Parse base query params (without programStage)
  const baseParams = {};
  if (queryParams) {
    for (const pair of queryParams.split('&')) {
      if (pair.includes('=')) {
        const [k, v] = pair.split('=', 1);
        if (k !== 'programStage') {
          baseParams[k] = v;
        }
      }
    }
  }

  // Ensure orgUnit is in the fields
  if (!baseParams.fields) {
    baseParams.fields = 'event,orgUnit,program,programStage,dataValues,status,created,lastUpdated';
  } else if (!baseParams.fields.includes('orgUnit')) {
    baseParams.fields += ',orgUnit';
  }

  baseParams.paging = 'false';
  baseParams.pageSize = pageSize;

  // Determine program stages
  const stages = programStages.length ? programStages : (queryParams ? extractProgramStages(queryParams) : [null]);

  let allEvents = [];
  let totalFetched = 0;

  for (const stage of stages) {
    const params = { ...baseParams };
    if (stage) {
      params.programStage = stage;
    }

    try {
      const result = await runPython({
        module: 'openfn/python/dhis2_client.py',
        function: 'DHIS2Client.from_config',
        args: [configuration],
      }).then(client => runPython({
        module: 'openfn/python/dhis2_client.py',
        function: 'client.get',
        args: ['tracker/events', params],
      }));

      const events = result.instances || result.events || [];
      totalFetched += events.length;
      allEvents = allEvents.concat(events);
    } catch (err) {
      throw new Error(`Failed to fetch events for programStage=${stage}: ${err.message}`);
    }
  }

  return {
    ...state,
    events: allEvents,
    fetchedCount: totalFetched,
    cursor,
    correlationId,
    nextCursor: null,
    pageInfo: {
      offset: 0,
      pageSize: allEvents.length,
      total: allEvents.length,
    },
  };
};

function extractProgramStages(queryParams) {
  const stages = [];
  for (const pair of queryParams.split('&')) {
    if (pair.includes('=')) {
      const [k, v] = pair.split('=', 1);
      if (k === 'programStage') {
        stages.push(v);
      }
    }
  }
  return stages;
}
