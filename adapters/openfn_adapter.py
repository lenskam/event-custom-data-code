"""
openfn adapter for event-custom-data-code mediator.

Provides an openfn-compatible job interface that can be used with:
- @openfn/language-python (openfn's Python language package)
- As a standalone script called via shell adaptor

openfn Job Interface:
- Input: state (dict) and configuration (dict)
- Output: transformed state (dict)

The job receives:
{
  "state": {
    "data": [...]  # events data or reference to events
  },
  "configuration": {
    "dhis2_base_url": "...",
    "dhis2_user": "...",
    "dhis2_pass": "...",
    "dhis2_pat": "...",        # Personal Access Token (Bearer)
    "attribute_code": "code_bunec",
    "events_query_params": "...",
    "mapping_csv_path": "...",  # optional
    ...
  }
}

Returns:
{
  "state": {
    "data": [...],  # transformed events
    "metadata": {...}
  }
}

Auth Methods (priority order):
1. dhis2_pat (PAT Bearer token) - recommended for automation
2. dhis2_user + dhis2_pass (Basic Auth)
3. Credentials passed via OpenHIM channel (if applicable)
"""

import json
import logging
import sys
from typing import Any, Dict, List, Optional

from core.config import read_config, validate_config, load_dotenv
from core.dhis2_client import DHIS2Client
from core.mapping import resolve_attribute_map, resolve_cec_map, resolve_dataelement_map, resolve_option_map, MappingConfigurationError
from core.transformer import transform_events, transform_data_values

logger = logging.getLogger(__name__)


def fetch_events(client: DHIS2Client, query_params: str, page_size: str = '1000',
                 program_stages: list = None) -> List[Dict[str, Any]]:
    """
    Fetch events from DHIS2 with given query parameters.

    Args:
        client: DHIS2Client instance
        query_params: Base query parameters (without programStage)
        page_size: Page size for the request
        program_stages: Optional list of programStage IDs. If provided, fetches
            events for each programStage and combines results. If not provided,
            uses programStage from query_params (backward compatibility).
    """
    # Parse base query params (without programStage)
    base_params = {}
    if query_params:
        for pair in query_params.split('&'):
            if '=' in pair:
                k, v = pair.split('=', 1)
                if k != 'programStage':  # Skip programStage from base params
                    base_params[k] = v

    # Ensure we get the orgUnit field in response
    if 'fields' not in base_params:
        base_params['fields'] = 'event,orgUnit,program,programStage,dataValues,status,created,lastUpdated'
    elif 'orgUnit' not in base_params['fields']:
        base_params['fields'] += ',orgUnit'

    # DHIS2 ignores paging=false - pageSize controls the number of results
    base_params['paging'] = 'false'
    base_params['pageSize'] = page_size

    # Determine program stages to fetch
    stages = program_stages or []
    if not stages:
        # Backward compatibility: extract programStage from query_params
        if query_params:
            for pair in query_params.split('&'):
                if '=' in pair:
                    k, v = pair.split('=', 1)
                    if k == 'programStage':
                        stages.append(v)

    if not stages:
        logger.warning("No programStage specified, fetching without programStage filter")
        stages = [None]

    all_events = []
    for stage in stages:
        params = base_params.copy()
        if stage:
            params['programStage'] = stage
            logger.info(f"Fetching events for programStage={stage}")
        else:
            logger.info("Fetching events (no programStage filter)")

        try:
            result = client.get('tracker/events', params=params)
            # The tracker API returns "instances"; the classic API returns "events"
            events = result.get('instances') or result.get('events') or []
            logger.info(f"Fetched {len(events)} events for programStage={stage}")
            all_events.extend(events)
        except Exception as e:
            logger.error(f"Failed to fetch events for programStage={stage}: {e}")
            raise

    logger.info(f"Total events fetched across all programStages: {len(all_events)}")
    return all_events


def run_openfn_job(state: Dict[str, Any], configuration: Dict[str, Any]) -> Dict[str, Any]:
    """
    Main openfn job function.

    Args:
        state: Current state (can contain existing data)
        configuration: Job configuration (environment variables)

    Returns:
        Updated state with transformed events
    """
    logger.info("Starting openfn job: event-custom-data-code")

    # Load .env file if present (existing env vars and job configuration win)
    load_dotenv()

    # Normalize configuration keys: openfn typically uses UPPER_CASE env var names
    # but our config uses lowercase_with_underscores
    key_mapping = {
        'DHIS2_BASE_URL': 'dhis2_base_url',
        'DHIS2_USER': 'dhis2_user',
        'DHIS2_PASS': 'dhis2_pass',
        'DHIS2_PAT': 'dhis2_pat',
        'DHIS2_PAGE_SIZE': 'page_size',
        'OPENHIM_DHIS2_CHANNEL': 'openhim_dhis2_channel',
        'ATTRIBUTE_CODE': 'attribute_code',
        'ATTRIBUTE_ID': 'attribute_id',
        'EVENTS_QUERY_PARAMS': 'events_query_params',
        'EVENT_QUERY_DEFAULT': 'event_query_default',
        'MAPPING_CSV_PATH': 'mapping_csv_path',
        'MAPPING_CSV_DELIMITER': 'mapping_csv_delimiter',
        'MAPPING_CSV_UID_COL': 'mapping_csv_uid_col',
        'MAPPING_CSV_CODE_COL': 'mapping_csv_code_col',
        'CEC_ATTRIBUTE_CODE': 'cec_attribute_code',
        'CEC_ATTRIBUTE_ID': 'cec_attribute_id',
        'TRANSFORM_CEC': 'transform_cec',
        'DATAELEMENT_MAPPING_CSV_PATH': 'dataelement_mapping_csv_path',
        'DATAELEMENT_MAPPING_CSV_DELIMITER': 'dataelement_mapping_csv_delimiter',
        'DATAELEMENT_MAPPING_DHIS2_COL': 'dataelement_mapping_dhis2_col',
        'DATAELEMENT_MAPPING_SIGEC_COL': 'dataelement_mapping_sigec_col',
        'TRANSFORM_DATAELEMENTS': 'transform_dataelements',
        'OPTION_MAPPING_CSV_PATH': 'option_mapping_csv_path',
        'OPTION_MAPPING_CSV_DELIMITER': 'option_mapping_csv_delimiter',
        'OPTION_MAPPING_DHIS2_COL': 'option_mapping_dhis2_col',
        'OPTION_MAPPING_SIGEC_COL': 'option_mapping_sigec_col',
        'TRANSFORM_OPTIONS': 'transform_options',
    }
    normalized_config = {}
    boolean_keys = {'transform_cec', 'transform_dataelements', 'transform_options'}
    for k, v in configuration.items():
        normalized_key = key_mapping.get(k, k.lower())
        if normalized_key in boolean_keys and isinstance(v, str):
            v = v.strip().lower() == 'true'
        normalized_config[normalized_key] = v

    # Merge configuration with environment variables
    # Configuration from openfn takes precedence over env vars
    config = read_config()
    config.update(normalized_config)

    # Check if events are provided in state (bypasses DHIS2 fetch)
    events_in_state = state.get('data') is not None

    # Validate required config - only require DHIS2 creds if we need to fetch from DHIS2
    require_dhis2_creds = not events_in_state
    error = validate_config(config, require_dhis2_creds=require_dhis2_creds)
    if error:
        raise ValueError(f"Configuration error: {error}")

    # Initialize DHIS2 client from config (supports PAT, Basic Auth, or OpenHIM-passed creds)
    client = DHIS2Client.from_config(config)

    # Resolve the org unit mapping. When MAPPING_CSV_PATH is configured the
    # CSV is the only source - DHIS2 organisationUnits is never queried.
    attr_map, mapping_source = resolve_attribute_map(client, config)
    logger.info(f"Resolved {len(attr_map)} org unit mappings from {mapping_source}")

    # Resolve the CEC attribute mapping from DHIS2. CEC is independent of the
    # orgUnit CSV mapping, so it is still resolved when MAPPING_CSV_PATH is
    # configured.
    transform_cec = config.get('transform_cec', True)
    if transform_cec:
        cec_map, cec_source = resolve_cec_map(client, config)
        logger.info(f"Resolved {len(cec_map)} CEC mappings from {cec_source} (transform_cec={transform_cec})")
    else:
        cec_map = {}
        cec_source = 'disabled'
        logger.info("CEC resolution disabled (transform_cec=false)")

    # Resolve DataElement mapping from CSV (Phase 6)
    transform_dataelements = config.get('transform_dataelements', True)
    dataelement_map, de_source = resolve_dataelement_map(config)
    logger.info(f"Resolved {len(dataelement_map)} DataElement mappings from {de_source} (transform_dataelements={transform_dataelements})")

    # Resolve Option mapping from CSV (Phase 6)
    transform_options = config.get('transform_options', True)
    option_map, opt_source = resolve_option_map(config)
    logger.info(f"Resolved {len(option_map)} Option mappings from {opt_source} (transform_options={transform_options})")

    # Determine events source:
    # 1. If state has data, use it (for chaining jobs)
    # 2. Otherwise fetch from DHIS2 using query params - prefer EVENT_QUERY_DEFAULT if set
    events = state.get('data')
    if events is None:
        logger.info("No events in state, fetching from DHIS2")
        query_params = config.get('event_query_default') or config.get('events_query_params')
        program_stages = config.get('program_stages', [])
        events = fetch_events(client, query_params, config.get('page_size', '1000'), program_stages)
    else:
        logger.info(f"Using {len(events)} events from state")

    # Transform events (orgUnit replacement + CEC attachment)
    result = transform_events(events, attr_map, cec_map=cec_map, transform_cec=transform_cec)

    # Transform data element IDs and option codes in dataValues (Phase 6)
    de_result = transform_data_values(
        result['events'],
        dataelement_map=dataelement_map,
        option_map=option_map,
        transform_dataelements=transform_dataelements,
        transform_options=transform_options
    )
    result['events'] = de_result['events']
    result['metadata'].update(de_result['metadata'])

    # Return updated state
    new_state = {
        **state,
        'data': result['events'],
        'metadata': result['metadata']
    }

    logger.info(f"Transformation complete: replaced={result['metadata']['replacedCount']}, missing={result['metadata']['missingCount']}, cecReplaced={result['metadata'].get('cecReplacedCount', 0)}, deReplaced={result['metadata'].get('dataelementReplacedCount', 0)}, optReplaced={result['metadata'].get('optionReplacedCount', 0)}")
    return new_state


# For @openfn/language-python compatibility
# The language package expects a function named `handler` or similar
# We'll export run_openfn_job as the main entry point

# For direct CLI usage (shell adaptor)
def main():
    """CLI entry point for shell adaptor."""
    # Read input from stdin (JSON with state and configuration)
    try:
        input_data = json.load(sys.stdin)
    except json.JSONDecodeError as e:
        print(json.dumps({"error": f"Invalid JSON input: {e}"}), file=sys.stderr)
        sys.exit(1)

    state = input_data.get('state', {})
    configuration = input_data.get('configuration', {})

    try:
        result_state = run_openfn_job(state, configuration)
        # Output only the state (openfn expects this)
        json.dump(result_state, sys.stdout, ensure_ascii=False)
        print()  # newline
        sys.exit(0)
    except Exception as e:
        logger.exception("Job failed")
        print(json.dumps({"error": str(e)}), file=sys.stderr)
        sys.exit(1)


if __name__ == '__main__':
    # Configure logging to stderr
    logging.basicConfig(
        level=logging.INFO,
        format='%(asctime)s - %(levelname)s - %(message)s',
        stream=sys.stderr
    )
    main()