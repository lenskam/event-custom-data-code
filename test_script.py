#!/usr/bin/env python3
"""
Test script for event-orgunit-custom-code mediator.

Uses the specific event query:
/api/tracker/events?orgUnit=cfCqpzvsgXZ&orgUnitMode=DESCENDENTS
&programStage=k0wtavEb314&fields=event,orgUnit,orgUnitName,occurredAt,updateAt,dataValues[dataElement,value]&updatedAfter=20251008&updatedBefore=20261023

Can run in mock mode (default, no DHIS2 required) or real mode (requires DHIS2 credentials).
"""

import argparse
import copy
import json
import logging
import sys
from typing import Dict, Any, List, Optional

# Add parent directory to path for imports
sys.path.insert(0, '/home/kamdemlens/projects/intero-DHIS2-SIGEC/IT Special Consultant - Interopérabilité DHIS2-SIGEC 2026/src/openhim-mediators/event-orgunit-custom-code')

from core.config import read_config, validate_config, load_dotenv
from core.dhis2_client import DHIS2Client
from core.mapping import resolve_attribute_map, MappingConfigurationError
from core.transformer import transform_events

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    stream=sys.stderr
)
logger = logging.getLogger(__name__)

# User's specific event query parameters
DEFAULT_EVENT_QUERY = (
    "orgUnit=cfCqpzvsgXZ&orgUnitMode=DESCENDENTS"
    "&programStage=k0wtavEb314"
    "&fields=event,orgUnit,orgUnitName,occurredAt,updatedAt,dataValues[dataElement,value]"
    "&updatedAfter=20251008&updatedBefore=20261023"
)

# Mock DHIS2 responses for testing.
# The mock events use orgUnit UIDs that exist in the shipped mapping.csv
# (TXOrkshA5jJ, hzc0KeiErBl) plus one deliberately unknown UID, so mock mode
# exercises a real transformation whether the mapping comes from the CSV or
# from the mocked DHIS2 attribute lookup.
MOCK_ORG_UNITS = {
    "organisationUnits": [
        {"id": "TXOrkshA5jJ", "attributeValues": [{"attribute": {"code": "code_bunec"}, "value": "BUNEC001"}]},
        {"id": "hzc0KeiErBl", "attributeValues": [{"attribute": {"code": "code_bunec"}, "value": "BUNEC002"}]},
        {"id": "fcggzuQcG9t", "attributeValues": [{"attribute": {"code": "code_bunec"}, "value": "BUNEC003"}]},
        {"id": "HEajp2nwJsO", "attributeValues": [{"attribute": {"code": "code_bunec"}, "value": "BUNEC004"}]},
    ]
}

MOCK_EVENTS = {
    "events": [
        {
            "event": "evt001",
            "orgUnit": "TXOrkshA5jJ",
            "orgUnitName": "Health Facility A",
            "occurredAt": "2025-11-01T10:00:00.000",
            "lastUpdated": "2025-11-01T10:00:00.000",
            "programStage": "k0wtavEb314",
            "dataValues": [
                {"dataElement": "de1", "value": "100"},
                {"dataElement": "de2", "value": "200"}
            ]
        },
        {
            "event": "evt002",
            "orgUnit": "hzc0KeiErBl",
            "orgUnitName": "Health Facility B",
            "occurredAt": "2025-11-02T14:30:00.000",
            "lastUpdated": "2025-11-02T14:30:00.000",
            "programStage": "k0wtavEb314",
            "dataValues": [
                {"dataElement": "de1", "value": "150"},
                {"dataElement": "de2", "value": "250"}
            ]
        },
        {
            "event": "evt003",
            "orgUnit": "fcggzuQcG9t",
            "orgUnitName": "Health Facility C",
            "occurredAt": "2025-11-03T09:15:00.000",
            "lastUpdated": "2025-11-03T09:15:00.000",
            "programStage": "k0wtavEb314",
            "dataValues": [
                {"dataElement": "de1", "value": "75"},
                {"dataElement": "de2", "value": "125"}
            ]
        },
        {
            "event": "evt004",
            "orgUnit": "unknown_org_unit",
            "orgUnitName": "Unknown Facility",
            "occurredAt": "2025-11-04T16:45:00.000",
            "lastUpdated": "2025-11-04T16:45:00.000",
            "programStage": "k0wtavEb314",
            "dataValues": [
                {"dataElement": "de1", "value": "50"},
                {"dataElement": "de2", "value": "75"}
            ]
        }
    ]
}


class MockDHIS2Client:
    """Mock DHIS2 client for testing without real DHIS2."""

    def __init__(self, *args, **kwargs):
        pass

    def get(self, endpoint: str, params: Optional[Dict] = None) -> Dict[str, Any]:
        logger.info(f"MOCK GET {endpoint} params={params}")
        if 'organisationUnits' in endpoint or 'orgUnits' in endpoint:
            return MOCK_ORG_UNITS
        elif 'events' in endpoint:
            return MOCK_EVENTS
        return {}


def fetch_events_mock(client: Any, query_params: str) -> List[Dict[str, Any]]:
    """Fetch events using mock client."""
    logger.info(f"Fetching events with params: {query_params}")
    result = client.get('tracker/events', params={})
    events = result.get('events', [])
    # transform_events mutates the event dicts in place, so hand out copies
    events = copy.deepcopy(events)
    logger.info(f"Fetched {len(events)} events (mock)")
    return events


def fetch_events_real(client: DHIS2Client, query_params: str, page_size: str = '1000') -> List[Dict[str, Any]]:
    """Fetch events from real DHIS2."""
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

    # DHIS2 ignores paging=false - pageSize controls the number of results
    params['paging'] = 'false'
    if 'pageSize' not in params:
        params['pageSize'] = page_size

    try:
        result = client.get('tracker/events', params=params)
        # The tracker API returns "instances"; the classic API returns "events"
        events = result.get('instances') or result.get('events') or []
    except Exception as e:
        logger.error(f"Failed to fetch events: {e}")
        raise

    logger.info(f"Fetched {len(events)} events")
    return events


def run_test(mock_mode: bool = True, csv_path: Optional[str] = None,
             query_params: Optional[str] = None) -> int:
    """
    Run the test.

    Args:
        mock_mode: Use mock data instead of real DHIS2
        csv_path: Optional path to CSV mapping file
        query_params: Optional query parameters (defaults to user's query)

    Returns:
        Exit code (0 for success, 1 for error)
    """
    query = query_params or DEFAULT_EVENT_QUERY

    # Prepare config
    load_dotenv()
    config = read_config()
    config['events_query_params'] = query
    if csv_path:
        config['mapping_csv_path'] = csv_path

    effective_csv = (config.get('mapping_csv_path') or '').strip()

    print("=" * 60)
    print("event-orgunit-custom-code Test Script")
    print("=" * 60)
    print(f"Mode: {'MOCK' if mock_mode else 'REAL (DHIS2)'}")
    print(f"Query: {query}")
    print(f"CSV Mapping: {effective_csv or 'None (using DHIS2 attributes)'}")
    print("=" * 60)

    # Load CSV mapping if provided
    if mock_mode:
        # Use mock client
        client = MockDHIS2Client()
        fetch_events_fn = fetch_events_mock
    else:
        # Validate required config for real mode
        error = validate_config(config, require_dhis2_creds=True)
        if error:
            print(f"\n❌ Configuration Error: {error}")
            return 1

        # Use real DHIS2 client
        client = DHIS2Client.from_config(config)
        fetch_events_fn = fetch_events_real

    page_size = config.get('page_size', '1000')

    # Resolve the org unit mapping. When a CSV path is configured the CSV is
    # the only source - DHIS2 organisationUnits is never queried.
    csv_configured = bool((config.get('mapping_csv_path') or '').strip())
    try:
        attr_map, mapping_source = resolve_attribute_map(client, config)
    except MappingConfigurationError as e:
        print(f"\n❌ Mapping Configuration Error: {e}")
        return 1

    if mapping_source == 'csv':
        print(f"\n📄 Loaded {len(attr_map)} org unit mappings from CSV "
              f"({config['mapping_csv_path']}) - DHIS2 org unit lookup skipped")
    else:
        print(f"\n📡 Loaded {len(attr_map)} org unit mappings from DHIS2 attributes")

    # Fetch events
    print("\n📡 Fetching events...")
    if mock_mode:
        events = fetch_events_fn(client, query)
    else:
        events = fetch_events_fn(client, query, page_size)
    print(f"   Fetched {len(events)} events")

    # Transform events
    print("\n🔄 Transforming events...")
    result = transform_events(events, attr_map)

    # Output results
    print("\n" + "=" * 60)
    print("RESULTS")
    print("=" * 60)
    print(f"Total Events: {result['metadata']['totalEvents']}")
    print(f"Replaced:     {result['metadata']['replacedCount']}")
    print(f"Missing:      {result['metadata']['missingCount']}")

    print("\nTransformed Events:")
    for event in result['events']:
        original = event.get('orgUnit', 'N/A')
        print(f"  - Event: {event.get('event', 'N/A')}, orgUnit: {original}")

    # Validation
    print("\n" + "=" * 60)
    print("VALIDATION")
    print("=" * 60)

    success = True

    if result['metadata']['totalEvents'] == 0:
        # The query itself matched no events - the mediator worked correctly,
        # there was simply nothing to transform.
        print("  ⚠️  No events matched the query (the request succeeded)")
    else:
        # Check all events have orgUnit transformed (except missing ones)
        for event in result['events']:
            ou = event.get('orgUnit')
            if not ou:
                print(f"  ❌ Event {event.get('event')}: orgUnit missing")
                success = False
            elif ou in attr_map.values():
                print(f"  ✅ Event {event.get('event')}: orgUnit correctly transformed to {ou}")
            else:
                print(f"  ⚠️  Event {event.get('event')}: orgUnit not transformed (kept original: {ou})")

        # Check metadata counts
        if result['metadata']['replacedCount'] > 0:
            print(f"  ✅ Replaced count: {result['metadata']['replacedCount']}")
        else:
            print(f"  ❌ No events were transformed")
            success = False

    print("\n" + "=" * 60)
    if success:
        print("✅ ALL TESTS PASSED")
    else:
        print("❌ SOME TESTS FAILED")
    print("=" * 60)

    # Output full result as JSON for programmatic use
    print("\nFull Result (JSON):")
    print(json.dumps(result, indent=2, ensure_ascii=False))

    return 0 if success else 1


def main():
    parser = argparse.ArgumentParser(
        description='Test script for event-orgunit-custom-code mediator',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=f"""
Examples:
  # Run in mock mode (default, no DHIS2 needed)
  python test_script.py

  # Run in mock mode with CSV mapping
  python test_script.py --csv mapping.csv.example

  # Run against real DHIS2 (requires DHIS2 credentials in .env)
  python test_script.py --real

  # Run with custom query
  python test_script.py --query "program=xxx&orgUnit=yyy"
        """
    )
    parser.add_argument(
        '--real',
        action='store_true',
        help='Run against real DHIS2 (requires DHIS2 credentials)'
    )
    parser.add_argument(
        '--mock',
        action='store_true',
        help='Run in mock mode (default)'
    )
    parser.add_argument(
        '--csv',
        metavar='PATH',
        help='Path to CSV mapping file'
    )
    parser.add_argument(
        '--query',
        metavar='QUERY',
        help='Event query parameters (default: user\'s specific query)'
    )
    parser.add_argument(
        '-v', '--verbose',
        action='store_true',
        help='Enable verbose logging'
    )

    args = parser.parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    # Determine mode (default to mock)
    mock_mode = not args.real

    return run_test(
        mock_mode=mock_mode,
        csv_path=args.csv,
        query_params=args.query
    )


if __name__ == '__main__':
    sys.exit(main())