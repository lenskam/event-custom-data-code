#!/usr/bin/env python3
"""
openfn Mediator: event-custom-data-code

Transforms DHIS2 events by replacing orgUnit UID with a custom code (e.g., code_bunec).
Runs as an openfn job via stdin/stdout JSON protocol (state in → state out).

Can be used with:
- @openfn/language-python (import and call run_openfn_job)
- openfn shell adaptor (this script as executable)
- openfn CLI for local testing

Config via environment variables (or openfn job configuration):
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
- TRANSFORM_CEC: Set false to skip the DHIS2 CEC lookup
- DATAELEMENT_MAPPING_CSV_PATH: Optional DataElement CSV mapping path
- OPTION_MAPPING_CSV_PATH: Optional Option code CSV mapping path

Usage with openfn shell adaptor:
    echo '{"state": {}, "configuration": {"EVENTS_QUERY_PARAMS": "..."}}' | python3 openfn-event-orgunit-custom-code.py

Usage with @openfn/language-python:
    from adapters.openfn_adapter import run_openfn_job
    result = run_openfn_job(state, configuration)

Usage with openfn CLI (local testing):
    openfn run job.yml --state '{}' --configuration '{"EVENTS_QUERY_PARAMS": "..."}'
"""

import logging
import sys

from adapters.openfn_adapter import main

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(levelname)s - %(message)s',
    stream=sys.stderr
)

if __name__ == '__main__':
    main()