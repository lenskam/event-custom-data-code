#!/usr/bin/env python3
"""
OpenHIM Mediator: event-custom-data-code

Transforms DHIS2 events by replacing orgUnit UID with a custom code (e.g., code_bunec).
Runs as an OpenHIM mediator via stdin/stdout JSON protocol.

Config via environment variables:
- DHIS2_BASE_URL: Base URL for DHIS2 API
- ATTRIBUTE_CODE: Org unit attribute code holding the custom code (default: code_bunec)
- EVENTS_QUERY_PARAMS: Query params for events endpoint (e.g., program=xxx&orgUnit=yyy&fields=...)
- DHIS2_USER: DHIS2 username for Basic Auth
- DHIS2_PASS: DHIS2 password for Basic Auth
- MAPPING_CSV_PATH: Path to orgUnit CSV mapping (orgunit_uid,custom_code)
- MAPPING_CSV_DELIMITER: CSV delimiter (default: ,)
- MAPPING_CSV_UID_COL: Column name for orgUnit UID (default: orgUnit_uid)
- MAPPING_CSV_CODE_COL: Column name for custom code (default: custom_code)
- CEC_ATTRIBUTE_CODE: CEC attribute code (default: cec)
- DATAELEMENT_MAPPING_CSV_PATH: Optional DataElement CSV mapping path
- OPTION_MAPPING_CSV_PATH: Optional Option code CSV mapping path

Usage as OpenHIM mediator:
    OpenHIM passes incoming message via stdin as JSON, expects JSON on stdout.

Usage as standalone CLI:
    echo '{"config": {"EVENTS_QUERY_PARAMS": "program=xxx&orgUnit=yyy"}}' | python3 event-orgunit-custom-code.py
    # Or with CSV mapping:
    MAPPING_CSV_PATH=mappings/orgunit_mapping.csv python3 event-orgunit-custom-code.py < input.json
"""

import logging
import sys

from adapters.openhim_adapter import run_openhim_mediator

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    stream=sys.stderr
)

if __name__ == '__main__':
    sys.exit(run_openhim_mediator())