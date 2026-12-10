/**
 * OpenFn job: sync-mappings
 *
 * Pushes a validated mapping CSV to the mediator admin endpoint
 * (`PUT /admin/mappings/{type}`). The mediator validates columns, duplicate
 * UIDs and the BUNEC pattern, stores a versioned copy, and atomically swaps
 * the active mapping.
 *
 * Requires an admin bearer token (ADMIN_BEARER_TOKEN on the mediator).
 *
 * Input state:
 *   mediatorBaseUrl - base URL of the mediator
 *   adminToken      - admin bearer token
 *   mappingType     - 'orgunit' | 'dataelement' | 'option'
 *   mappingContent  - CSV string to upload
 *   filename        - e.g. 'orgunit_mapping.csv'
 *
 * Output state:
 *   mappingUploaded - true
 *   versionId       - the new mapping version id
 *   mappingType
 */

const axios = require('axios');

module.exports = async function (state) {
  const baseUrl = (state.mediatorBaseUrl || state.baseUrl || '').replace(/\/$/, '');
  const adminToken = state.adminToken;
  const mappingType = state.mappingType;
  const mappingContent = state.mappingContent;
  const filename = state.filename || `${mappingType}_mapping.csv`;

  if (!mappingType) {
    throw new Error('mappingType is required (orgunit | dataelement | option)');
  }
  if (typeof mappingContent !== 'string' || !mappingContent.trim()) {
    throw new Error('mappingContent (CSV string) is required');
  }

  const response = await axios.put(
    `${baseUrl}/admin/mappings/${mappingType}`,
    { content: mappingContent },
    {
      headers: {
        'Content-Type': 'application/json',
        Authorization: `Bearer ${adminToken}`,
      },
    }
  );

  return {
    ...state,
    mappingUploaded: true,
    versionId: response.data.version_id,
    mappingType,
  };
};
