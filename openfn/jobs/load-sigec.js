/**
 * OpenFn job: load-sigec
 *
 * Receives a page of transformed events and upserts them to SIGEC, batching
 * at 500 and forwarding X-Correlation-ID. Idempotency key is `source_ref`
 * (set by the mediator as `event:{eventUID}`), so SIGEC upserts on it and
 * re-runs are safe.
 *
 * The mediator does NOT call SIGEC directly — OpenFn owns Load.
 *
 * Input state:
 *   events        - transformed events for this page
 *   sigecBaseUrl  - SIGEC base URL
 *   sigecApiKey   - SIGEC API key
 *   correlationId - X-Correlation-ID to forward
 *   batchSize     - batch size (default 500)
 *
 * Output state:
 *   upsertedCount - number of events upserted
 *   errorCount    - number of events that errored
 *   errors        - array of error details
 *   loadStatus    - 'success' | 'partial_failure'
 */

const axios = require('axios');

module.exports = async function (state) {
  const events = state.events || [];
  const baseUrl = (state.sigecBaseUrl || state.baseUrl || '').replace(/\/$/, '');
  const apiKey = state.sigecApiKey;
  const correlationId = state.correlationId;
  const batchSize = state.batchSize || 500;

  let upsertedCount = 0;
  let errorCount = 0;
  const errors = [];

  for (let i = 0; i < events.length; i += batchSize) {
    const batch = events.slice(i, i + batchSize);
    try {
      const response = await axios.post(
        `${baseUrl}/api/upsert`,
        { events: batch },
        {
          headers: {
            'Content-Type': 'application/json',
            'X-Correlation-ID': correlationId,
            Authorization: `Bearer ${apiKey}`,
          },
        }
      );
      upsertedCount +=
        (response.data && response.data.upsertedCount) || batch.length;
    } catch (err) {
      errorCount += batch.length;
      errors.push({
        offset: i,
        batchSize: batch.length,
        message: err.message,
        sourceRefs: batch.map((e) => e.source_ref).filter(Boolean),
      });
    }
  }

  return {
    ...state,
    upsertedCount,
    errorCount,
    errors,
    loadStatus: errorCount === 0 ? 'success' : 'partial_failure',
  };
};
