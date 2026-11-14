"""
Mapping module for event-orgunit-custom-code mediator.

Provides functions to load orgUnit UID -> custom code mapping from CSV or DHIS2.
"""

import csv
import logging
import os
from typing import Dict, Any

from .dhis2_client import DHIS2Client

logger = logging.getLogger(__name__)


def load_csv_mapping(config: Dict[str, Any]) -> Dict[str, str]:
    """
    Load orgUnit UID -> custom code mapping from CSV file.

    Expected CSV columns (configurable via config):
    - orgUnit_uid (default): The DHIS2 orgUnit UID
    - custom_code (default): The custom code to replace with (e.g., code_bunec value)

    Args:
        config: Configuration dictionary with CSV options

    Returns:
        Dict mapping orgUnit UID -> custom code (empty if no CSV path provided)
    """
    csv_path = config.get('mapping_csv_path', '')
    if not csv_path:
        return {}

    if not os.path.exists(csv_path):
        logger.warning(f"Mapping CSV file not found: {csv_path}")
        return {}

    delimiter = config.get('mapping_csv_delimiter', ',')
    uid_col = config.get('mapping_csv_uid_col', 'orgUnit_uid')
    code_col = config.get('mapping_csv_code_col', 'custom_code')

    logger.info(f"Loading mapping from CSV: {csv_path}")
    attr_map = {}

    try:
        with open(csv_path, 'r', encoding='utf-8') as f:
            reader = csv.DictReader(f, delimiter=delimiter)
            for row in reader:
                ou_uid = row.get(uid_col, '').strip()
                code_value = row.get(code_col, '').strip()
                if ou_uid and code_value:
                    attr_map[ou_uid] = code_value
                    logger.debug(f"Mapped {ou_uid} -> {code_value}")
    except Exception as e:
        logger.error(f"Failed to read mapping CSV: {e}")
        raise

    logger.info(f"Loaded {len(attr_map)} mappings from CSV")
    return attr_map


def fetch_orgunit_attribute_map(client: DHIS2Client, attribute_code: str) -> Dict[str, str]:
    """
    Fetch all org units with the specified attribute code from DHIS2.

    Returns a mapping: orgUnit UID -> attribute value (e.g., code_bunec).

    Args:
        client: DHIS2Client instance
        attribute_code: Org unit attribute code to fetch

    Returns:
        Dict mapping orgUnit UID -> attribute value
    """
    logger.info(f"Fetching org units with attribute code: {attribute_code}")

    # DHIS2 filter syntax: filter=attributeValues.attribute.code:eq:code_bunec
    filter_str = f"attributeValues.attribute.code:eq:{attribute_code}"
    params = {
        'fields': 'id,attributeValues[attribute,value]',
        'filter': filter_str,
        'paging': 'false'
    }

    try:
        result = client.get('api/orgUnits', params=params)
        org_units = result.get('organisationUnits', [])
    except Exception as e:
        logger.error(f"Failed to fetch org units: {e}")
        raise

    attr_map = {}
    for ou in org_units:
        ou_id = ou.get('id')
        attr_values = ou.get('attributeValues', [])
        for av in attr_values:
            attr = av.get('attribute', {})
            if attr.get('code') == attribute_code or attr.get('id') == attribute_code:
                value = av.get('value')
                if value:
                    attr_map[ou_id] = value
                    logger.debug(f"Mapped {ou_id} -> {value}")
                break

    logger.info(f"Built attribute map with {len(attr_map)} org units")
    return attr_map