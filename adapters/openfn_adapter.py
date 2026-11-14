"""
openfn adapter for event-orgunit-custom-code mediator.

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
"""

import json
import logging
import sys
from typing import Any, Dict, List, Optional

# Add parent directory to path for imports
sys.path.insert(0, '/home/kamdemlens/projects/intero-DHIS2-SIGEC/IT Special Consultant - Interopérabilité DHIS2-SIGEC 2026/src/openhim-mediators/event-orgunit-custom-code')

from core.config import read_config, validate_config
from core.dhis2_client import DHIS2Client
from core.mapping import load_csv_mapping, fetch_orgunit_attribute_map
from core.transformer import transform_events

logger = logging.getLogger(__name__)


def fetch_events(client: DHIS2Client, query_params: str) -> List[Dict[str, Any]]:
    """Fetch events from DHIS2 with given query parameters."""
    logger.info(f"Fetching events with params: {query_params}")

    # Parse query params string into dict
    params = {}
    if query_params:
        for pair in query_params.split('&'):
            if '=' in pair:
                k, v = pair.split('=', 1)
                params[k] = v

    # Ensure we get the orgUnit field in response
    if 'fields' not in params:
        params['fields'] = 'event,orgUnit,program,programStage,dataValues,status,created,lastUpdated'
    elif 'orgUnit' not in params['fields']:
        params['fields'] += ',orgUnit'

    params['paging'] = 'false'

    try:
        result = client.get('api/events', params=params)
        events = result.get('events', [])
    except Exception as e:
        logger.error(f"Failed to fetch events: {e}")
        raise

    logger.info(f"Fetched {len(events)} events")
    return events


def run_openfn_job(state: Dict[str, Any], configuration: Dict[str, Any]) -> Dict[str, Any]:
    """
    Main openfn job function.

    Args:
        state: Current state (can contain existing data)
        configuration: Job configuration (environment variables)

    Returns:
        Updated state with transformed events
    """
    logger.info("Starting openfn job: event-orgunit-custom-code")

    # Merge configuration with environment variables
    # Configuration from openfn takes precedence over env vars
    config = read_config()
    config.update(configuration)

    # Validate required config
    error = validate_config(config, require_dhis2_creds=True)
    if error:
        raise ValueError(f"Configuration error: {error}")

    # Load CSV mapping if provided (bypasses DHIS2 attribute fetch)
    attr_map = load_csv_mapping(config)
    use_csv_mapping = bool(attr_map)

    # Initialize DHIS2 client
    client = DHIS2Client(
        base_url=config['dhis2_base_url'],
        username=config['dhis2_user'],
        password=config['dhis2_pass']
    )

    # Fetch org unit attribute map from DHIS2 if not using CSV mapping
    if not use_csv_mapping:
        logger.info("No CSV mapping provided, fetching org unit attributes from DHIS2")
        attr_map = fetch_orgunit_attribute_map(client, config['attribute_code'])
    else:
        logger.info("Using CSV mapping for orgUnit -> custom code transformation")

    # Determine events source:
    # 1. If state has data, use it (for chaining jobs)
    # 2. Otherwise fetch from DHIS2 using query params
    events = state.get('data')
    if events is None:
        logger.info("No events in state, fetching from DHIS2")
        events = fetch_events(client, config['events_query_params'])
    else:
        logger.info(f"Using {len(events)} events from state")

    # Transform events
    result = transform_events(events, attr_map)

    # Return updated state
    new_state = {
        **state,
        'data': result['events'],
        'metadata': result['metadata']
    }

    logger.info(f"Transformation complete: replaced={result['metadata']['replacedCount']}, missing={result['metadata']['missingCount']}")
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