/**
 * OpenFn job: healthcheck
 *
 * Polls `/health` and `/version` on the mediator. Fails the run if either is
 * unhealthy or missing, so OpenFn can alert on mediator failure.
 *
 * The `/health` endpoint doubles as the OpenHIM heartbeat (returns 200 OK
 * when the mediator is up).
 *
 * Input state:
 *   mediatorBaseUrl - base URL of the mediator
 *
 * Output state:
 *   health           - /health response body
 *   version          - /version response body
 *   healthStatus     - 'ok'
 *   mediatorGitSha   - git SHA from /version
 *   mediatorBuildDate - build date from /version
 */

const axios = require('axios');

module.exports = async function (state) {
  const baseUrl = (state.mediatorBaseUrl || state.baseUrl || '').replace(/\/$/, '');

  const [healthRes, versionRes] = await Promise.all([
    axios.get(`${baseUrl}/health`),
    axios.get(`${baseUrl}/version`),
  ]);

  const health = healthRes.data || {};
  const version = versionRes.data || {};

  if (health.status !== 'ok') {
    throw new Error(`Mediator unhealthy: ${JSON.stringify(health)}`);
  }

  return {
    ...state,
    health,
    version,
    healthStatus: 'ok',
    mediatorGitSha: version.git_sha,
    mediatorBuildDate: version.build_date,
  };
};
