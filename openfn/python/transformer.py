"""
Transformer module for OpenFN Python bridge.

Provides functions to transform events by replacing orgUnit UID with custom code,
attaching CEC values, and transforming data element IDs and option codes in
event data values.

Adapted from the mediator's core/transformer.py for OpenFN job usage.
"""

import logging
from typing import Dict, List, Any, Optional

logger = logging.getLogger(__name__)


def transform_events(events: List[Dict[str, Any]], attr_map: Dict[str, str],
                     cec_map: Optional[Dict[str, str]] = None,
                     transform_cec: bool = True) -> Dict[str, Any]:
    """Replace each event's orgUnit UID with the custom code from attribute map,
    and optionally attach the CEC value for each event's orgUnit.

    Args:
        events: List of DHIS2 event dictionaries
        attr_map: Mapping of orgUnit UID -> custom code
        cec_map: Optional mapping of orgUnit UID -> CEC value
        transform_cec: Whether to attach CEC values to events

    Returns:
        Dictionary with transformed events and metadata
    """
    if attr_map is None:
        attr_map = {}
    if cec_map is None:
        cec_map = {}

    replaced = 0
    missing = 0
    cec_replaced = 0
    cec_missing = 0
    transformed = []

    for event in events:
        ou_uid = event.get('orgUnit')
        if not ou_uid:
            logger.warning(f"Event {event.get('event')} has no orgUnit field")
            transformed.append(event)
            continue

        original_ou_uid = ou_uid

        # Replace orgUnit with custom code
        new_value = attr_map.get(ou_uid)
        if new_value:
            event['orgUnit'] = new_value
            replaced += 1
            logger.debug(f"Replaced orgUnit {ou_uid} -> {new_value}")
        else:
            missing += 1
            logger.warning(f"No attribute mapping for orgUnit {ou_uid}, keeping original")

        # Attach CEC value using the original orgUnit UID
        if transform_cec and cec_map:
            cec_value = cec_map.get(original_ou_uid)
            if cec_value:
                event['cec'] = cec_value
                cec_replaced += 1
                logger.debug(f"CEC set for orgUnit {original_ou_uid} -> {cec_value}")
            else:
                cec_missing += 1
                logger.debug(f"No CEC value for orgUnit {original_ou_uid}")

        transformed.append(event)

    return {
        'events': transformed,
        'metadata': {
            'totalEvents': len(events),
            'replacedCount': replaced,
            'missingCount': missing,
            'cecReplacedCount': cec_replaced,
            'cecMissingCount': cec_missing
        }
    }


def transform_data_values(events: List[Dict[str, Any]],
                          dataelement_map: Optional[Dict[str, str]] = None,
                          option_map: Optional[Dict[str, str]] = None,
                          transform_dataelements: bool = True,
                          transform_options: bool = True) -> Dict[str, Any]:
    """Transform data element IDs and option codes in event dataValues.

    For each event's dataValues list:
    - Replaces 'dataElement' UID with SIGEC ID from dataelement_map
    - Replaces 'value' with SIGEC option code from option_map if it matches

    Args:
        events: List of DHIS2 event dictionaries (each may have a 'dataValues' list)
        dataelement_map: Optional mapping of DHIS2 data element UID -> SIGEC ID
        option_map: Optional mapping of DHIS2 option code -> SIGEC option code
        transform_dataelements: Whether to replace data element IDs
        transform_options: Whether to replace option code values

    Returns:
        Dictionary with transformed events and metadata
    """
    if dataelement_map is None:
        dataelement_map = {}
    if option_map is None:
        option_map = {}

    de_replaced = 0
    de_missing = 0
    opt_replaced = 0
    opt_missing = 0
    events_with_datavalues = 0
    transformed = []

    for event in events:
        data_values = event.get('dataValues')
        if not data_values:
            transformed.append(event)
            continue

        events_with_datavalues += 1
        new_data_values = []

        for dv in data_values:
            new_dv = dict(dv)  # shallow copy to avoid mutating original

            # Transform data element ID
            de_uid = new_dv.get('dataElement')
            if transform_dataelements and de_uid:
                sigec_id = dataelement_map.get(de_uid)
                if sigec_id:
                    new_dv['dataElement'] = sigec_id
                    de_replaced += 1
                    logger.debug(f"DataElement replaced {de_uid} -> {sigec_id}")
                else:
                    de_missing += 1
                    logger.debug(f"No DataElement mapping for {de_uid}, keeping original")

            # Transform option code value
            value = new_dv.get('value')
            if transform_options and value is not None and value != '':
                sigec_value = option_map.get(value)
                if sigec_value:
                    new_dv['value'] = sigec_value
                    opt_replaced += 1
                    logger.debug(f"Option replaced {value} -> {sigec_value}")
                else:
                    opt_missing += 1
                    logger.debug(f"No Option mapping for value '{value}', keeping original")

            new_data_values.append(new_dv)

        event['dataValues'] = new_data_values
        transformed.append(event)

    return {
        'events': transformed,
        'metadata': {
            'eventsWithDataValues': events_with_datavalues,
            'dataelementReplacedCount': de_replaced,
            'dataelementMissingCount': de_missing,
            'optionReplacedCount': opt_replaced,
            'optionMissingCount': opt_missing
        }
    }


def transform_all(events: List[Dict[str, Any]], config: Dict[str, Any],
                  attr_map: Dict[str, str], cec_map: Dict[str, str],
                  dataelement_map: Dict[str, str], option_map: Dict[str, str]) -> Dict[str, Any]:
    """Convenience function: run all transforms in sequence.

    This is the single entry point OpenFN jobs typically call for the transform step.

    Args:
        events: Raw DHIS2 events
        config: Configuration dict (controls which transforms run)
        attr_map: orgUnit -> custom code map
        cec_map: orgUnit -> CEC value map
        dataelement_map: dataElement UID -> SIGEC ID map
        option_map: option code -> SIGEC option code map

    Returns:
        Dict with transformed events and aggregated metadata
    """
    transform_cec = config.get('transform_cec', True)
    transform_dataelements = config.get('transform_dataelements', True)
    transform_options = config.get('transform_options', True)

    result = transform_events(events, attr_map, cec_map=cec_map, transform_cec=transform_cec)

    de_result = transform_data_values(
        result['events'],
        dataelement_map=dataelement_map,
        option_map=option_map,
        transform_dataelements=transform_dataelements,
        transform_options=transform_options
    )
    result['events'] = de_result['events']
    result['metadata'].update(de_result['metadata'])

    return result
