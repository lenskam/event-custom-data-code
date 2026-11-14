"""
Transformer module for event-orgunit-custom-code mediator.

Provides function to transform events by replacing orgUnit UID with custom code.
"""

import logging
from typing import Dict, List, Any

logger = logging.getLogger(__name__)


def transform_events(events: List[Dict[str, Any]], attr_map: Dict[str, str]) -> Dict[str, Any]:
    """
    Replace each event's orgUnit UID with the custom code from attribute map.

    Args:
        events: List of DHIS2 event dictionaries
        attr_map: Mapping of orgUnit UID -> custom code

    Returns:
        Dictionary with transformed events and metadata
    """
    # Handle None attr_map
    if attr_map is None:
        attr_map = {}

    replaced = 0
    missing = 0
    transformed = []

    for event in events:
        ou_uid = event.get('orgUnit')
        if not ou_uid:
            logger.warning(f"Event {event.get('event')} has no orgUnit field")
            transformed.append(event)
            continue

        new_value = attr_map.get(ou_uid)
        if new_value:
            event['orgUnit'] = new_value
            replaced += 1
            logger.debug(f"Replaced orgUnit {ou_uid} -> {new_value}")
        else:
            missing += 1
            logger.warning(f"No attribute mapping for orgUnit {ou_uid}, keeping original")

        transformed.append(event)

    return {
        'events': transformed,
        'metadata': {
            'totalEvents': len(events),
            'replacedCount': replaced,
            'missingCount': missing
        }
    }