"""
Configuration module for event-custom-data-code mediator.

Reads configuration from environment variables with sensible defaults.
Supports configurable event query parameters including programStage (repeatable),
updatedAfter, updatedBefore, and updatedBy. Also supports event_query_default
for overriding default query parameters.
Also supports OpenHIM DHIS2 channel path prefix.
"""

import os
from typing import Dict, Any, Optional


def _strip_inline_comment(value: str) -> str:
    """
    Strip a trailing inline comment from an unquoted .env value.

    A '#' only starts a comment when it is preceded by whitespace, so values
    such as 'pa#ss' keep the '#'. Quoted values are returned untouched.

    Args:
        value: The raw (already whitespace-stripped) value

    Returns:
        The value without its inline comment
    """
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        # Quoted - a '#' inside the quotes is part of the value
        return value

    hash_index = value.find('#')
    if hash_index == -1:
        return value

    # Only treat it as a comment if preceded by whitespace
    if hash_index == 0 or value[hash_index - 1].isspace():
        return value[:hash_index].rstrip()

    return value


def load_dotenv(path: str = '.env', override: bool = False) -> Dict[str, str]:
    """
    Load a .env file into os.environ without external dependencies.

    Existing environment variables are preserved unless override=True.
    Values may be quoted with single or double quotes; lines starting with
    '#' are ignored. Unquoted values may carry a trailing inline comment
    (e.g. 'MAPPING_CSV_PATH=mappings/orgunit_mapping.csv  # or leave empty').

    Args:
        path: Path to the .env file
        override: Whether .env values should override existing env vars

    Returns:
        Dict of the values that were loaded
    """
    loaded: Dict[str, str] = {}

    if not os.path.isfile(path):
        return loaded

    try:
        with open(path, 'r', encoding='utf-8') as f:
            for raw_line in f:
                line = raw_line.strip()
                if not line or line.startswith('#') or '=' not in line:
                    continue

                key, value = line.split('=', 1)
                key = key.strip()
                value = value.strip()

                # Strip a trailing inline comment, then matching surrounding quotes
                value = _strip_inline_comment(value).strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
                    value = value[1:-1]

                if not key:
                    continue

                loaded[key] = value
                if override or key not in os.environ:
                    os.environ[key] = value
    except OSError as e:
        print(f"Warning: could not read {path}: {e}")

    return loaded


def read_config(overrides: Optional[Dict[str, Any]] = None) -> Dict[str, str]:
    """
    Read configuration from environment variables.

    Args:
        overrides: Optional dictionary to override config values (e.g., from incoming message)

    Returns:
        Dictionary with configuration values
    """
    # Combine base URL with OpenHIM channel path if configured
    _base_url = os.getenv('DHIS2_BASE_URL', 'https://165.211.23.6:5000')
    _channel = os.getenv('OPENHIM_DHIS2_CHANNEL', os.getenv('openhim_dhis2_channel', ''))
    if _channel and not _base_url.rstrip('/').endswith(_channel.strip('/')):
        _base_url = _base_url.rstrip('/') + '/' + _channel.strip('/')

    config = {
        'dhis2_base_url': _base_url,
        'attribute_code': os.getenv('ATTRIBUTE_CODE', 'code_bunec'),
        # Explicit attribute UID - optional, tried first when resolving the
        # org unit -> custom code mapping (some DHIS2 deployments expose the
        # attribute UID only, not its code)
        'attribute_id': os.getenv('ATTRIBUTE_ID', ''),
        # Page size for tracker/event queries (DHIS2 ignores paging=false)
        'page_size': os.getenv('DHIS2_PAGE_SIZE', '1000'),
        # Event query parameters - support programStage as repeatable
        'events_query_params': os.getenv('EVENTS_QUERY_PARAMS', ''),
        'event_query_default': os.getenv('EVENT_QUERY_DEFAULT', ''),
        # Program stages to fetch (comma-separated). If empty, falls back to
        # programStage in events_query_params / event_query_default.
        'program_stages': [s.strip() for s in os.getenv('PROGRAM_STAGES', '').split(',') if s.strip()],
        # DHIS2 Credentials - Choose ONE method:
        # Option 1: Personal Access Token (PAT) - RECOMMENDED for automation
        # Option 2: Basic Auth (username/password)
        'dhis2_user': os.getenv('DHIS2_USER', ''),
        'dhis2_pass': os.getenv('DHIS2_PASS', ''),
        'dhis2_pat': os.getenv('DHIS2_PAT', ''),  # Personal Access Token (Bearer)
        'dhis2_timeout': int(os.getenv('DHIS2_TIMEOUT', '120')),
        # CSV mapping options
        'mapping_csv_path': os.getenv('MAPPING_CSV_PATH', ''),
        'mapping_csv_delimiter': os.getenv('MAPPING_CSV_DELIMITER', ','),
        'mapping_csv_uid_col': os.getenv('MAPPING_CSV_UID_COL', 'orgUnit_uid'),
        'mapping_csv_code_col': os.getenv('MAPPING_CSV_CODE_COL', 'custom_code'),
        # CEC Attribute Transformation (Phase 5)
        'cec_attribute_code': os.getenv('CEC_ATTRIBUTE_CODE', 'cec'),
        'cec_attribute_id': os.getenv('CEC_ATTRIBUTE_ID', ''),
        'transform_cec': os.getenv('TRANSFORM_CEC', 'true').lower() == 'true',
        # DataElement & Option Transformation (Phase 6)
        'dataelement_mapping_csv_path': os.getenv('DATAELEMENT_MAPPING_CSV_PATH', ''),
        'dataelement_mapping_csv_delimiter': os.getenv('DATAELEMENT_MAPPING_CSV_DELIMITER', ','),
        'dataelement_mapping_dhis2_col': os.getenv('DATAELEMENT_MAPPING_DHIS2_COL', 'dhis2_id'),
        'dataelement_mapping_sigec_col': os.getenv('DATAELEMENT_MAPPING_SIGEC_COL', 'sigec_id'),
        'transform_dataelements': os.getenv('TRANSFORM_DATAELEMENTS', 'true').lower() == 'true',
        'option_mapping_csv_path': os.getenv('OPTION_MAPPING_CSV_PATH', ''),
        'option_mapping_csv_delimiter': os.getenv('OPTION_MAPPING_CSV_DELIMITER', ','),
        'option_mapping_dhis2_col': os.getenv('OPTION_MAPPING_DHIS2_COL', 'dhis2_option_code'),
        'option_mapping_sigec_col': os.getenv('OPTION_MAPPING_SIGEC_COL', 'sigec_option_code'),
        'transform_options': os.getenv('TRANSFORM_OPTIONS', 'true').lower() == 'true',
        # Sync Log & Duplicate Management
        'sync_db_path': os.getenv('SYNC_DB_PATH', 'sync_log.db'),
        'sync_log_rotation_size_mb': int(os.getenv('SYNC_LOG_ROTATION_SIZE_MB', '10')),
        'sync_log_retention_days': int(os.getenv('SYNC_LOG_RETENTION_DAYS', '30')),
        'sync_duplicate_mode': os.getenv('SYNC_DUPLICATE_MODE', 'prompt'),
        # Target System (SIGEC BUNEC)
        'target_system_name': os.getenv('TARGET_SYSTEM_NAME', 'SIGEC-BUNEC'),
        # OpenHIM channel for target system (optional) - OpenHIM routes events via this channel
        'target_system_channel': os.getenv('TARGET_SYSTEM_CHANNEL', ''),
        # Sync confirmation mode: 'dhis2_get' | 'target_post'
        # 'dhis2_get': sync confirmed when DHIS2 GET returns 200 OK (recommended)
        # 'target_post': sync confirmed only when target POST returns 200 OK (legacy)
        'sync_confirmation_mode': os.getenv('SYNC_CONFIRMATION_MODE', 'dhis2_get'),
        # Legacy direct target system API (only used if sync_confirmation_mode=target_post)
        # Authentication: Choose ONE method (API Key takes priority over Basic Auth)
        # Option A: API Key via header
        'target_system_url': os.getenv('TARGET_SYSTEM_URL', ''),
        'target_system_api_key': os.getenv('TARGET_SYSTEM_API_KEY', ''),
        'target_system_api_key_header': os.getenv('TARGET_SYSTEM_API_KEY_HEADER', 'Authorization'),
        # Option B: Basic Auth
        'target_system_user': os.getenv('TARGET_SYSTEM_USER', ''),
        'target_system_pass': os.getenv('TARGET_SYSTEM_PASS', ''),
        'target_system_timeout': int(os.getenv('TARGET_SYSTEM_TIMEOUT', '30')),
        'target_system_verify_ssl': os.getenv('TARGET_SYSTEM_VERIFY_SSL', 'true').lower() == 'true',
        # Security options (explicit opt-in required)
        'target_system_allow_insecure_ssl': os.getenv('TARGET_SYSTEM_ALLOW_INSECURE_SSL', 'false').lower() == 'true',
        'target_system_allow_private_ips': os.getenv('TARGET_SYSTEM_ALLOW_PRIVATE_IPS', 'false').lower() == 'true',
        # Validation Configuration (Phase 7)
        'validate_input': os.getenv('VALIDATE_INPUT', 'false').lower() == 'true',
        'validate_output': os.getenv('VALIDATE_OUTPUT', 'false').lower() == 'true',
        'validation_strict': os.getenv('VALIDATION_STRICT', 'false').lower() == 'true',
        'validation_rules_path': os.getenv('VALIDATION_RULES_PATH', ''),
        # Database Mapping Configuration (Phase 8)
        'mapping_db_url': os.getenv('MAPPING_DB_URL', ''),
        'mapping_db_query_orgunit': os.getenv('MAPPING_DB_QUERY_ORGUNIT', ''),
        'mapping_db_query_dataelement': os.getenv('MAPPING_DB_QUERY_DATAELEMENT', ''),
        'mapping_db_query_option': os.getenv('MAPPING_DB_QUERY_OPTION', ''),
        'mapping_db_uid_col': os.getenv('MAPPING_DB_UID_COL', 'uid'),
        'mapping_db_code_col': os.getenv('MAPPING_DB_CODE_COL', 'code'),
        # Delivery mode: 'mediator' (default, sync log + OpenHIM channel) or
        # 'openfn' (deliver=false, returns transformed events without delivery)
        'delivery_mode': os.getenv('DELIVERY_MODE', 'mediator'),
        # Correlation ID - set from incoming request header (X-Correlation-ID)
        'correlation_id': os.getenv('X_CORRELATION_ID', ''),
    }

    # Apply overrides if provided (e.g., from OpenHIM message config)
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
        # Accept either PAT (Bearer) or Basic Auth (user+pass)
        has_pat = bool(config.get('dhis2_pat'))
        has_basic = bool(config.get('dhis2_user') and config.get('dhis2_pass'))
        if not has_pat and not has_basic:
            return 'DHIS2 credentials required: provide either DHIS2_PAT (Personal Access Token) or DHIS2_USER+DHIS2_PASS (Basic Auth)'

    # Use event_query_default if provided, otherwise fall back to events_query_params
    query_params = config.get('event_query_default') or config.get('events_query_params')
    if not query_params:
        return 'EVENTS_QUERY_PARAMS or EVENT_QUERY_DEFAULT is required'

    return None