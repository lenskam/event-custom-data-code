/**
 * OpenFn job: extract-transform
 *
 * Calls the mediator `POST /event-custom-data-code?dry_run=true` with cursor
 * paging, emitting ONE page of transformed events per run. OpenFn loops by
 * re-triggering this job with `nextCursor` until `done` is true, then hands
 * each page to `load-sigec`.
 *
 * The mediator owns Extract + Transform; OpenFn never edits mediator Python.
 *
 * Input state:
 *   mediatorBaseUrl - base URL of the mediator (OpenHIM route)
 *   pageSize        - page size (default 500, max 1000)
 *   cursor          - cursor token for paging (empty = first page)
 *   correlationId   - X-Correlation-ID to forward (auto-generated if absent)
 *
 * Output state:
 *   events      - transformed events for this page
 *   nextCursor  - cursor for the next page (null when done)
 *   pageInfo    - { offset, pageSize, total }
 *   done        - true when no more pages
 *   correlationId
 */

const axios = require('axios');
const { randomUUID } = require('crypto');

module.exports = async function (state) {
  const baseUrl = (state.mediatorBaseUrl || state.baseUrl || '').replace(/\/$/, '');
  const pageSize = state.pageSize || 500;
  const cursor = state.cursor || '';
  const correlationId = state.correlationId || randomUUID();

  const qs = `dry_run=true&page_size=${pageSize}${cursor ? `&cursor=${encodeURIComponent(cursor)}` : ''}`;
  const url = `${baseUrl}/event-custom-data-code?${qs}`;

  const response = await axios.post(
    url,
    {},
    {
      headers: {
        'Content-Type': 'application/json',
        'X-Correlation-ID': correlationId,
      },
    }
  );

  const body = response.data || {};
  const metadata = body.metadata || {};
  const events = body.events || [];

  return {
    ...state,
    events,
    nextCursor: metadata.next_cursor || null,
    pageInfo: {
      offset: metadata.offset || 0,
      pageSize: metadata.page_size || pageSize,
      total: metadata.total || events.length,
    },
    correlationId,
    done: !metadata.next_cursor,
    mediatorStatus: response.status,
  };
};
