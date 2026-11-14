"""
Configuration module for event-orgunit-custom-code mediator.

Reads configuration from environment variables with sensible defaults.
"""

import os
from typing import Dict, Any, Optional


def read_config(overrides: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    """
    Read configuration from environment variables.

    Args:
        overrides: Optional dictionary to override config values (e.g., from incoming message)

    Returns:
        Dictionary with configuration values
    """
    config = {
        'dhis2_base_url': os.getenv('DHIS2_BASE_URL', 'https://165.211.23.6:5000/dhis2-api'),
        'attribute_code': os.getenv('ATTRIBUTE_CODE', 'code_bunec'),
        'events_query_params': os.getenv('EVENTS_QUERY_PARAMS', ''),
        'dhis2_user': os.getenv('DHIS2_USER', ''),
        'dhis2_pass': os.getenv('DHIS2_PASS', ''),
        # CSV mapping options
        'mapping_csv_path': os.getenv('MAPPING_CSV_PATH', ''),
        'mapping_csv_delimiter': os.getenv('MAPPING_CSV_DELIMITER', ','),
        'mapping_csv_uid_col': os.getenv('MAPPING_CSV_UID_COL', 'orgUnit_uid'),
        'mapping_csv_code_col': os.getenv('MAPPING_CSV_CODE_COL', 'custom_code'),
    }

    # Apply overrides if provided
    if overrides:
        config.update(overrides)

    return config


def validate_config(config: Dict[str, str], require_dhis2_creds: bool = True) -> Optional[str]:
    """
    Validate required configuration.

    Args:
        config: Configuration dictionary
        require_dhis2_creds: Whether DHIS2 credentials are required

    Returns:
        Error message string if validation fails, None if valid
    """
    if require_dhis2_creds:
        if not config.get('dhis2_user') or not config.get('dhis2_pass'):
            return 'DHIS2_USER and DHIS2_PASS environment variables are required for fetching events from DHIS2'

    if not config.get('events_query_params'):
        return 'EVENTS_QUERY_PARAMS is required'

    return None