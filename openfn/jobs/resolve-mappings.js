/**
 * OpenFN job: resolve-mappings
 *
 * Resolves all mapping maps via the bundled Python bridge
 * (openfn/python/mapping.py):
 *   - orgUnit -> custom code (CSV > DB > DHIS2 attribute)
 *   - CEC value (DHIS2 orgUnit attribute only)
 *   - DataElement ID -> SIGEC ID (CSV > DB)
 *   - Option code -> SIGEC option code (CSV > DB)
 *
 * This replaces the mediator's core/mapping.py resolution logic
 * called inside execute_mediator().
 *
 * Input state:
 *   configuration    - OpenFN job configuration (mapping paths, attribute codes, etc.)
 *   correlationId
 *
 * Output state:
 *   attrMap          - orgUnit UID -> custom code map
 *   attrMapSource    - 'csv' | 'db' | 'dhis2'
 *   cecMap           - orgUnit UID -> CEC value map
 *   cecMapSource     - 'dhis2'
 *   dataelementMap   - dataElement UID -> SIGEC ID map
 *   dataelementMapSource - 'csv' | 'db' | 'none'
 *   optionMap        - option code -> SIGEC option code map
 *   optionMapSource  - 'csv' | 'db' | 'none'
 *   mappingResolved  - true
 *   correlationId
 */

const { runPython } = require('@openfn/language-python');

module.exports = async function (state) {
  const configuration = state.configuration || {};
  const correlationId = state.correlationId;

  // Initialize DHIS2 client (needed for DHIS2-based mapping resolution)
  let client;
  try {
    client = await runPython({
      module: 'openfn/python/dhis2_client.py',
      function: 'DHIS2Client.from_config',
      args: [configuration],
    });
  } catch (err) {
    // DHIS2 client init may fail if no credentials; CSV-only mapping doesn't need it
    client = null;
  }

  // Resolve orgUnit -> custom code mapping
  let attrMap = {};
  let attrMapSource = 'none';
  if (client) {
    const attrResult = await runPython({
      module: 'openfn/python/mapping.py',
      function: 'resolve_attribute_map',
      args: [client, configuration],
    });
    attrMap = attrResult[0];
    attrMapSource = attrResult[1];
  }

  // Resolve CEC mapping (always from DHIS2)
  let cecMap = {};
  let cecMapSource = 'disabled';
  if (client && configuration.transform_cec !== 'false') {
    const cecResult = await runPython({
      module: 'openfn/python/mapping.py',
      function: 'resolve_cec_map',
      args: [client, configuration],
    });
    cecMap = cecResult[0];
    cecMapSource = cecResult[1];
  }

  // Resolve DataElement mapping (CSV or DB, no DHIS2 fallback)
  let dataelementMap = {};
  let dataelementMapSource = 'none';
  if (configuration.transform_dataelements !== 'false') {
    const deResult = await runPython({
      module: 'openfn/python/mapping.py',
      function: 'resolve_dataelement_map',
      args: [configuration],
    });
    dataelementMap = deResult[0];
    dataelementMapSource = deResult[1];
  }

  // Resolve Option mapping (CSV or DB, no DHIS2 fallback)
  let optionMap = {};
  let optionMapSource = 'none';
  if (configuration.transform_options !== 'false') {
    const optResult = await runPython({
      module: 'openfn/python/mapping.py',
      function: 'resolve_option_map',
      args: [configuration],
    });
    optionMap = optResult[0];
    optionMapSource = optResult[1];
  }

  return {
    ...state,
    attrMap,
    attrMapSource,
    cecMap,
    cecMapSource,
    dataelementMap,
    dataelementMapSource,
    optionMap,
    optionMapSource,
    mappingResolved: true,
    correlationId,
  };
};
