"""
OpenHIM adapter for event-orgunit-custom-code mediator.

Handles the OpenHIM mediator protocol: reads JSON from stdin, writes JSON to stdout.
"""

import json
import logging
import sys
from typing import Any, Dict, Optional

from core.config import read_config, validate_config
from core.dhis2_client import DHIS2Client
from core.mapping import load_csv_mapping, fetch_orgunit_attribute_map
from core.transformer import transform_events

logger = logging.getLogger(__name__)


def read_message() -> Dict[str, Any]:
    """Read the incoming OpenHIM message from stdin."""
    try:
        raw = sys.stdin.read()
        if not raw.strip():
            return {}
        return json.loads(raw)
    except json.JSONDecodeError as e:
        logger.error(f"Failed to parse stdin JSON: {e}")
        return {}


def run_mediator(config_overrides: Optional[Dict] = None) -> int:
    """
    Run the mediator core logic.

    Args:
        config_overrides: Optional config overrides (e.g., from incoming message)

    Returns:
        Exit code (0 for success, 1 for error)
    """
    try:
        # Read configuration
        config = read_config(config_overrides)

        # Validate required config
        error = validate_config(config, require_dhis2_creds=True)
        if error:
            error_result = {'error': 'Missing configuration', 'message': error}
            print(json.dumps(error_result))
            return 1

        # Load CSV mapping if provided (bypasses DHIS2 attribute fetch)
        attr_map = load_csv_mapping(config)
        use_csv_mapping = bool(attr_map)

        # Initialize DHIS2 client (needed for events fetching, and for attribute map if not using CSV)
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

        # Fetch events from DHIS2
        events = fetch_events(client, config['events_query_params'])

        # Transform events
        result = transform_events(events, attr_map)

        # Output result to stdout (OpenHIM captures this)
        print(json.dumps(result, ensure_ascii=False))

        logger.info(f"Transformation complete: replaced={result['metadata']['replacedCount']}, missing={result['metadata']['missingCount']}")
        return 0

    except Exception as e:
        error_result = {
            'error': 'Internal error',
            'message': str(e)
        }
        print(json.dumps(error_result))
        logger.exception("Unexpected error")
        return 1


def fetch_events(client: DHIS2Client, query_params: str) -> list:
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


def run_openhim_mediator() -> int:
    """
    Main entry point for OpenHIM mediator.

    Reads message from stdin, runs mediator, returns exit code.
    """
    # Read incoming message (may contain config overrides)
    message = read_message()
    config_overrides = message.get('config', {}) if message else {}

    return run_mediator(config_overrides)