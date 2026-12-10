"""
Mapping module for event-custom-data-code mediator.

Provides functions to load orgUnit UID -> custom code mapping from CSV or DHIS2.
"""

import csv
import logging
import os
from typing import Dict, Any, Optional, Tuple

from .dhis2_client import DHIS2Client
from .db_mapping import resolve_db_mapping, DBMappingError

logger = logging.getLogger(__name__)


class MappingConfigurationError(Exception):
    """Raised when a configured CSV mapping cannot be used.

    This is deliberately distinct from an empty mapping: a CSV that was
    explicitly configured but cannot be read is a configuration error, and
    must not be silently swallowed into a fallback to the DHIS2 attribute
    lookup.
    """


def _normalize_column(name: str) -> str:
    """Normalize a CSV header name for case-insensitive comparison.

    Strips whitespace, a UTF-8 BOM and surrounding quotes, and lowercases.
    """
    return (name or '').replace('﻿', '').strip().strip('"').strip("'").lower()


def _resolve_csv_path(csv_path: str) -> str:
    """
    Resolve the configured CSV path to an existing file.

    A relative path is resolved against the current working directory first,
    then against the mediator package directory. The latter lets a config
    such as 'MAPPING_CSV_PATH=mappings/orgunit_mapping.csv' keep working
    regardless of which directory the mediator is invoked from.

    Args:
        csv_path: The configured path

    Returns:
        The path as configured if nothing matched, otherwise the resolved path
    """
    if os.path.isabs(csv_path):
        return csv_path

    if os.path.exists(csv_path):
        return csv_path

    package_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    candidate = os.path.join(package_dir, csv_path)
    if os.path.exists(candidate):
        logger.info(f"Resolved relative mapping CSV path '{csv_path}' to '{candidate}'")
        return candidate

    return csv_path


def load_csv_mapping(config: Dict[str, Any]) -> Dict[str, str]:
    """
    Load orgUnit UID -> custom code mapping from CSV file.

    Expected CSV columns (configurable via config):
    - orgUnit_uid (default): The DHIS2 orgUnit UID
    - custom_code (default): The custom code to replace with (e.g., code_bunec value)

    Column names are matched case-insensitively, so the shipped
    mappings/orgunit_mapping.csv header 'orgunit_uid' matches the default
    'orgUnit_uid'.

    Args:
        config: Configuration dictionary with CSV options

    Returns:
        Dict mapping orgUnit UID -> custom code (empty if no CSV path provided)

    Raises:
        MappingConfigurationError: If a CSV path is configured but the file
            is missing, unreadable, lacks the expected columns, or has no
            usable rows.
    """
    csv_path = (config.get('mapping_csv_path') or '').strip()
    if not csv_path:
        return {}

    csv_path = _resolve_csv_path(csv_path)

    if not os.path.exists(csv_path):
        msg = (f"Mapping CSV file not found: {csv_path}. "
               "Set MAPPING_CSV_PATH to a readable file, or leave it empty to "
               "use the DHIS2 org unit attribute lookup.")
        logger.error(msg)
        raise MappingConfigurationError(msg)

    delimiter = config.get('mapping_csv_delimiter', ',')
    uid_col = config.get('mapping_csv_uid_col', 'orgUnit_uid')
    code_col = config.get('mapping_csv_code_col', 'custom_code')

    logger.info(f"Loading mapping from CSV: {csv_path}")
    attr_map = {}

    try:
        # utf-8-sig transparently strips a BOM if the file has one
        with open(csv_path, 'r', encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f, delimiter=delimiter)

            if reader.fieldnames is None:
                msg = f"Mapping CSV file is empty: {csv_path}"
                logger.error(msg)
                raise MappingConfigurationError(msg)

            # Resolve the configured column names against the actual header,
            # case-insensitively.
            header_lookup = {
                _normalize_column(field): field
                for field in reader.fieldnames
                if field is not None
            }

            resolved_uid = header_lookup.get(_normalize_column(uid_col))
            resolved_code = header_lookup.get(_normalize_column(code_col))

            missing = []
            if resolved_uid is None:
                missing.append(uid_col)
            if resolved_code is None:
                missing.append(code_col)

            if missing:
                msg = (
                    f"Mapping CSV {csv_path} is missing expected column(s): "
                    f"{', '.join(missing)}. "
                    f"Found columns: {', '.join(str(f) for f in reader.fieldnames)}. "
                    "Set MAPPING_CSV_UID_COL / MAPPING_CSV_CODE_COL to match the file."
                )
                logger.error(msg)
                raise MappingConfigurationError(msg)

            for row in reader:
                ou_uid = (row.get(resolved_uid) or '').strip()
                code_value = (row.get(resolved_code) or '').strip()
                if ou_uid and code_value:
                    attr_map[ou_uid] = code_value
                    logger.debug(f"Mapped {ou_uid} -> {code_value}")
    except MappingConfigurationError:
        raise
    except Exception as e:
        msg = f"Failed to read mapping CSV {csv_path}: {e}"
        logger.error(msg)
        raise MappingConfigurationError(msg)

    if not attr_map:
        msg = (f"Mapping CSV {csv_path} contains no usable rows "
               f"(expected non-empty values in '{resolved_uid}' and '{resolved_code}').")
        logger.error(msg)
        raise MappingConfigurationError(msg)

    logger.info(f"Loaded {len(attr_map)} mappings from CSV")
    return attr_map


def resolve_attribute_map(client: DHIS2Client, config: Dict[str, Any]) -> Tuple[Dict[str, str], str]:
    """
    Resolve the orgUnit UID -> custom code mapping from the configured source.

    Priority order:
    1. CSV (MAPPING_CSV_PATH) - authoritative, no fallback
    2. Database (MAPPING_DB_URL + MAPPING_DB_QUERY_ORGUNIT)
    3. DHIS2 org unit attribute (ATTRIBUTE_CODE / ATTRIBUTE_ID)

    Args:
        client: DHIS2Client instance (used for DHIS2 fallback)
        config: Configuration dictionary

    Returns:
        Tuple of (attr_map, source) where source is 'csv', 'db', or 'dhis2'

    Raises:
        MappingConfigurationError: If a configured CSV cannot be used.
    """
    csv_path = (config.get('mapping_csv_path') or '').strip()

    if csv_path:
        # Configured CSV is authoritative - never fall back to DB or DHIS2.
        attr_map = load_csv_mapping(config)
        logger.info(
            f"Using CSV mapping ({csv_path}) for orgUnit -> custom code "
            "transformation - skipping DB and DHIS2 org unit lookup"
        )
        return attr_map, 'csv'

    # Try DB mapping
    db_map, db_source = resolve_db_mapping(config, 'orgunit')
    if db_map:
        logger.info(f"Using DB mapping for orgUnit -> custom code transformation")
        return db_map, 'db'

    logger.info("No CSV or DB mapping configured, fetching org unit attributes from DHIS2")
    attr_map = fetch_orgunit_attribute_map(
        client,
        config['attribute_code'],
        config.get('attribute_id', '')
    )
    return attr_map, 'dhis2'


def fetch_orgunit_attribute_map(client: DHIS2Client, attribute_code: str,
                                attribute_id: str = '') -> Dict[str, str]:
    """
    Fetch all org units with the specified attribute from DHIS2.

    Returns a mapping: orgUnit UID -> attribute value (e.g., code_bunec).

    DHIS2 exposes an attribute either by its UID or by its code. Some
    deployments (and some proxies/channels) only expose the UID inside
    `attributeValues`, so the code filter can return nothing even though
    the attribute exists. This function therefore:

      1. tries filtering by attribute code,
      2. falls back to resolving the attribute UID from the code and
         filtering by UID,
      3. falls back to the explicitly configured attribute UID.

    Args:
        client: DHIS2Client instance
        attribute_code: Org unit attribute code to fetch (e.g., code_bunec)
        attribute_id: Optional explicit attribute UID, tried first if given

    Returns:
        Dict mapping orgUnit UID -> attribute value
    """
    logger.info(f"Fetching org units with attribute code: {attribute_code}")

    org_units = _query_org_units(client, f'attributeValues.attribute.id:eq:{attribute_id}') \
        if attribute_id else []

    if not org_units:
        org_units = _query_org_units(client, f'attributeValues.attribute.code:eq:{attribute_code}')

    if not org_units and not attribute_id:
        resolved_id = _resolve_attribute_id(client, attribute_code)
        if resolved_id:
            logger.info(f"Resolved attribute code '{attribute_code}' to UID '{resolved_id}'")
            org_units = _query_org_units(client, f'attributeValues.attribute.id:eq:{resolved_id}')
            attribute_id = resolved_id

    if not org_units:
        logger.warning(
            f"No org units found for attribute code '{attribute_code}'"
            + (f" / UID '{attribute_id}'" if attribute_id else '')
        )

    # Accept a match on either the attribute UID or its code
    wanted = {v for v in (attribute_code, attribute_id) if v}

    attr_map = {}
    for ou in org_units:
        ou_id = ou.get('id')
        attr_values = ou.get('attributeValues', [])
        for av in attr_values:
            attr = av.get('attribute', {}) or {}
            if not wanted or attr.get('id') in wanted or attr.get('code') in wanted:
                value = av.get('value')
                if value:
                    attr_map[ou_id] = value
                    logger.debug(f"Mapped {ou_id} -> {value}")
                break

    logger.info(f"Built attribute map with {len(attr_map)} org units")
    return attr_map


def _query_org_units(client: DHIS2Client, filter_str: str) -> list:
    """Query organisation units with a filter, returning [] on failure."""
    params = {
        'fields': 'id,attributeValues[attribute,value]',
        'filter': filter_str,
        'paging': 'false'
    }

    try:
        result = client.get('organisationUnits', params=params)
        return result.get('organisationUnits', [])
    except Exception as e:
        logger.error(f"Failed to fetch org units with filter '{filter_str}': {e}")
        return []


def _resolve_attribute_id(client: DHIS2Client, attribute_code: str) -> str:
    """Resolve an attribute code to its UID via the attributes endpoint."""
    try:
        result = client.get('attributes', params={
            'fields': 'id,code,name',
            'filter': f'code:eq:{attribute_code}',
            'paging': 'false'
        })
    except Exception as e:
        logger.warning(f"Could not resolve attribute id for code '{attribute_code}': {e}")
        return ''

    attributes = result.get('attributes', [])
    for attr in attributes:
        if attr.get('code') == attribute_code and attr.get('id'):
            return attr['id']

    if attributes and attributes[0].get('id'):
        return attributes[0]['id']

    return ''


def resolve_cec_map(client: DHIS2Client, config: Dict[str, Any]) -> Tuple[Dict[str, str], str]:
    """
    Resolve the orgUnit UID -> CEC value mapping from DHIS2.

    CEC values are always fetched from DHIS2 org unit attributes.
    There is no CSV fallback for CEC.

    Args:
        client: DHIS2Client instance
        config: Configuration dictionary

    Returns:
        Tuple of (cec_map, source) where source is always 'dhis2'
    """
    cec_attribute_code = config.get('cec_attribute_code', 'cec')
    cec_attribute_id = config.get('cec_attribute_id', '')

    logger.info(f"Fetching CEC attribute mapping from DHIS2 (code: {cec_attribute_code})")
    cec_map = fetch_cec_attribute_map(client, cec_attribute_code, cec_attribute_id)
    return cec_map, 'dhis2'


def fetch_cec_attribute_map(client: DHIS2Client, attribute_code: str,
                             attribute_id: str = '') -> Dict[str, str]:
    """
    Fetch all org units with the CEC attribute from DHIS2.

    Returns a mapping: orgUnit UID -> CEC value.

    Follows the same fallback strategy as fetch_orgunit_attribute_map:
    1. try filtering by attribute UID (if configured),
    2. fall back to filtering by attribute code,
    3. fall back to resolving the attribute UID from the code.
    """
    logger.info(f"Fetching org units with CEC attribute code: {attribute_code}")

    org_units = _query_org_units(client, f'attributeValues.attribute.id:eq:{attribute_id}') \
        if attribute_id else []

    if not org_units:
        org_units = _query_org_units(client, f'attributeValues.attribute.code:eq:{attribute_code}')

    if not org_units and not attribute_id:
        resolved_id = _resolve_attribute_id(client, attribute_code)
        if resolved_id:
            logger.info(f"Resolved CEC attribute code '{attribute_code}' to UID '{resolved_id}'")
            org_units = _query_org_units(client, f'attributeValues.attribute.id:eq:{resolved_id}')
            attribute_id = resolved_id

    if not org_units:
        logger.warning(
            f"No org units found for CEC attribute code '{attribute_code}'"
            + (f" / UID '{attribute_id}'" if attribute_id else '')
        )

    # Accept a match on either the attribute UID or its code
    wanted = {v for v in (attribute_code, attribute_id) if v}

    cec_map = {}
    for ou in org_units:
        ou_id = ou.get('id')
        attr_values = ou.get('attributeValues', [])
        for av in attr_values:
            attr = av.get('attribute', {}) or {}
            if not wanted or attr.get('id') in wanted or attr.get('code') in wanted:
                value = av.get('value')
                if value:
                    cec_map[ou_id] = value
                    logger.debug(f"CEC mapped {ou_id} -> {value}")
                break

    logger.info(f"Built CEC map with {len(cec_map)} org units")
    return cec_map


def load_dataelement_mapping(config: Dict[str, Any]) -> Dict[str, str]:
    """
    Load DHIS2 data element ID -> SIGEC ID mapping from CSV file.

    Expected CSV columns (configurable via config):
    - dhis2_id (default): The DHIS2 data element UID
    - sigec_id (default): The SIGEC data element ID

    Args:
        config: Configuration dictionary with CSV options

    Returns:
        Dict mapping DHIS2 data element ID -> SIGEC ID (empty if no CSV path provided)

    Raises:
        MappingConfigurationError: If a CSV path is configured but the file
            is missing, unreadable, lacks the expected columns, or has no
            usable rows.
    """
    csv_path = (config.get('dataelement_mapping_csv_path') or '').strip()
    if not csv_path:
        return {}

    csv_path = _resolve_csv_path(csv_path)

    if not os.path.exists(csv_path):
        msg = (f"DataElement mapping CSV file not found: {csv_path}. "
               "Set DATAELEMENT_MAPPING_CSV_PATH to a readable file, or leave it empty to skip.")
        logger.error(msg)
        raise MappingConfigurationError(msg)

    delimiter = config.get('dataelement_mapping_csv_delimiter', ',')
    dhis2_col = config.get('dataelement_mapping_dhis2_col', 'dhis2_id')
    sigec_col = config.get('dataelement_mapping_sigec_col', 'sigec_id')

    logger.info(f"Loading DataElement mapping from CSV: {csv_path}")
    attr_map = {}

    try:
        with open(csv_path, 'r', encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f, delimiter=delimiter)

            if reader.fieldnames is None:
                msg = f"DataElement mapping CSV file is empty: {csv_path}"
                logger.error(msg)
                raise MappingConfigurationError(msg)

            header_lookup = {
                _normalize_column(field): field
                for field in reader.fieldnames
                if field is not None
            }

            resolved_dhis2 = header_lookup.get(_normalize_column(dhis2_col))
            resolved_sigec = header_lookup.get(_normalize_column(sigec_col))

            missing = []
            if resolved_dhis2 is None:
                missing.append(dhis2_col)
            if resolved_sigec is None:
                missing.append(sigec_col)

            if missing:
                msg = (
                    f"DataElement mapping CSV {csv_path} is missing expected column(s): "
                    f"{', '.join(missing)}. "
                    f"Found columns: {', '.join(str(f) for f in reader.fieldnames)}. "
                    "Set DATAELEMENT_MAPPING_DHIS2_COL / DATAELEMENT_MAPPING_SIGEC_COL to match the file."
                )
                logger.error(msg)
                raise MappingConfigurationError(msg)

            for row in reader:
                de_uid = (row.get(resolved_dhis2) or '').strip()
                sigec_value = (row.get(resolved_sigec) or '').strip()
                if de_uid and sigec_value:
                    attr_map[de_uid] = sigec_value
                    logger.debug(f"DataElement mapped {de_uid} -> {sigec_value}")
    except MappingConfigurationError:
        raise
    except Exception as e:
        msg = f"Failed to read DataElement mapping CSV {csv_path}: {e}"
        logger.error(msg)
        raise MappingConfigurationError(msg)

    if not attr_map:
        msg = (f"DataElement mapping CSV {csv_path} contains no usable rows "
               f"(expected non-empty values in '{resolved_dhis2}' and '{resolved_sigec}').")
        logger.error(msg)
        raise MappingConfigurationError(msg)

    logger.info(f"Loaded {len(attr_map)} DataElement mappings from CSV")
    return attr_map


def load_option_mapping(config: Dict[str, Any]) -> Dict[str, str]:
    """
    Load DHIS2 option code -> SIGEC option code mapping from CSV file.

    Expected CSV columns (configurable via config):
    - dhis2_option_code (default): The DHIS2 option code
    - sigec_option_code (default): The SIGEC option code

    Args:
        config: Configuration dictionary with CSV options

    Returns:
        Dict mapping DHIS2 option code -> SIGEC option code (empty if no CSV path provided)

    Raises:
        MappingConfigurationError: If a CSV path is configured but the file
            is missing, unreadable, lacks the expected columns, or has no
            usable rows.
    """
    csv_path = (config.get('option_mapping_csv_path') or '').strip()
    if not csv_path:
        return {}

    csv_path = _resolve_csv_path(csv_path)

    if not os.path.exists(csv_path):
        msg = (f"Option mapping CSV file not found: {csv_path}. "
               "Set OPTION_MAPPING_CSV_PATH to a readable file, or leave it empty to skip.")
        logger.error(msg)
        raise MappingConfigurationError(msg)

    delimiter = config.get('option_mapping_csv_delimiter', ',')
    dhis2_col = config.get('option_mapping_dhis2_col', 'dhis2_option_code')
    sigec_col = config.get('option_mapping_sigec_col', 'sigec_option_code')

    logger.info(f"Loading Option mapping from CSV: {csv_path}")
    attr_map = {}

    try:
        with open(csv_path, 'r', encoding='utf-8-sig', newline='') as f:
            reader = csv.DictReader(f, delimiter=delimiter)

            if reader.fieldnames is None:
                msg = f"Option mapping CSV file is empty: {csv_path}"
                logger.error(msg)
                raise MappingConfigurationError(msg)

            header_lookup = {
                _normalize_column(field): field
                for field in reader.fieldnames
                if field is not None
            }

            resolved_dhis2 = header_lookup.get(_normalize_column(dhis2_col))
            resolved_sigec = header_lookup.get(_normalize_column(sigec_col))

            missing = []
            if resolved_dhis2 is None:
                missing.append(dhis2_col)
            if resolved_sigec is None:
                missing.append(sigec_col)

            if missing:
                msg = (
                    f"Option mapping CSV {csv_path} is missing expected column(s): "
                    f"{', '.join(missing)}. "
                    f"Found columns: {', '.join(str(f) for f in reader.fieldnames)}. "
                    "Set OPTION_MAPPING_DHIS2_COL / OPTION_MAPPING_SIGEC_COL to match the file."
                )
                logger.error(msg)
                raise MappingConfigurationError(msg)

            for row in reader:
                de_uid = (row.get(resolved_dhis2) or '').strip()
                sigec_value = (row.get(resolved_sigec) or '').strip()
                if de_uid and sigec_value:
                    attr_map[de_uid] = sigec_value
                    logger.debug(f"Option mapped {de_uid} -> {sigec_value}")
    except MappingConfigurationError:
        raise
    except Exception as e:
        msg = f"Failed to read Option mapping CSV {csv_path}: {e}"
        logger.error(msg)
        raise MappingConfigurationError(msg)

    if not attr_map:
        msg = (f"Option mapping CSV {csv_path} contains no usable rows "
               f"(expected non-empty values in '{resolved_dhis2}' and '{resolved_sigec}').")
        logger.error(msg)
        raise MappingConfigurationError(msg)

    logger.info(f"Loaded {len(attr_map)} Option mappings from CSV")
    return attr_map


def resolve_dataelement_map(config: Dict[str, Any]) -> Tuple[Dict[str, str], str]:
    """
    Resolve the DHIS2 data element ID -> SIGEC ID mapping from the configured source.

    Priority order:
    1. CSV (DATAELEMENT_MAPPING_CSV_PATH) - authoritative, no fallback
    2. Database (MAPPING_DB_URL + MAPPING_DB_QUERY_DATAELEMENT)

    Args:
        config: Configuration dictionary

    Returns:
        Tuple of (dataelement_map, source) where source is 'csv', 'db', or 'none'
    """
    csv_path = (config.get('dataelement_mapping_csv_path') or '').strip()

    if csv_path:
        attr_map = load_dataelement_mapping(config)
        logger.info(
            f"Using CSV mapping ({csv_path}) for DataElement -> SIGEC "
            "transformation"
        )
        return attr_map, 'csv'

    # Try DB mapping
    db_map, db_source = resolve_db_mapping(config, 'dataelement')
    if db_map:
        logger.info(f"Using DB mapping for DataElement -> SIGEC transformation")
        return db_map, 'db'

    logger.info("No DataElement mapping CSV or DB configured, skipping DataElement transformation")
    return {}, 'none'


def resolve_option_map(config: Dict[str, Any]) -> Tuple[Dict[str, str], str]:
    """
    Resolve the DHIS2 option code -> SIGEC option code mapping from the configured source.

    Priority order:
    1. CSV (OPTION_MAPPING_CSV_PATH) - authoritative, no fallback
    2. Database (MAPPING_DB_URL + MAPPING_DB_QUERY_OPTION)

    Args:
        config: Configuration dictionary

    Returns:
        Tuple of (option_map, source) where source is 'csv', 'db', or 'none'
    """
    csv_path = (config.get('option_mapping_csv_path') or '').strip()

    if csv_path:
        attr_map = load_option_mapping(config)
        logger.info(
            f"Using CSV mapping ({csv_path}) for Option -> SIGEC "
            "transformation"
        )
        return attr_map, 'csv'

    # Try DB mapping
    db_map, db_source = resolve_db_mapping(config, 'option')
    if db_map:
        logger.info(f"Using DB mapping for Option -> SIGEC transformation")
        return db_map, 'db'

    logger.info("No Option mapping CSV or DB configured, skipping Option transformation")
    return {}, 'none'