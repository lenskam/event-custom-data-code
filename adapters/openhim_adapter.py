"""
OpenHIM adapter for event-custom-data-code mediator.

Handles the OpenHIM mediator protocol: reads JSON from stdin, writes JSON to stdout.
Supports multiple DHIS2 auth methods:
- Basic Auth (dhis2_user/dhis2_pass)
- PAT Bearer token (dhis2_pat)
- Credentials passed via OpenHIM message config overrides

Sync confirmation modes:
- dhis2_get: Sync confirmed when events successfully fetched from DHIS2 (200 OK) [DEFAULT]
- target_post: Sync confirmed only when target system POST returns 200 OK (legacy, requires TARGET_SYSTEM_URL)

Target system routing:
- If TARGET_SYSTEM_CHANNEL is configured, the mediator includes channel info in response
- OpenHIM core routes transformed events to the target system via this channel
- The mediator does NOT make direct HTTP calls to the target system
"""

import json
import logging
import sys
from typing import Any, Dict, Optional

import requests

from core.config import read_config, validate_config, load_dotenv
from core.dhis2_client import DHIS2Client
from core.mapping import resolve_attribute_map, resolve_cec_map, resolve_dataelement_map, resolve_option_map, MappingConfigurationError
from core.transformer import transform_events, transform_data_values
from core.sync_log import create_sync_log_manager
from core.validation import create_validators_from_config, ValidationPipeline
from core.version import get_version_info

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
    Run the mediator core logic and write the JSON result to stdout.

    This is the CLI/stdin/stdout adapter. Use execute_mediator() when the
    caller needs the result and HTTP status without writing to stdout.
    """
    result, exit_code, _http_status = execute_mediator(config_overrides)
    print(json.dumps(result, ensure_ascii=False))
    return exit_code


def execute_mediator(
    config_overrides: Optional[Dict] = None,
    load_env: bool = True
) -> tuple[Dict[str, Any], int, int]:
    """
    Execute the mediator core logic without writing the result to stdout.

    Args:
        config_overrides: Optional safe config overrides (e.g., from an HTTP request)
        load_env: Whether to load .env first. Long-running adapters should load
            environment once at startup and pass False here.

    Returns:
        (result_payload, exit_code, http_status)
    """
    try:
        # Load .env file if present (existing env vars win)
        if load_env:
            load_dotenv()

        # Read configuration (env vars + OpenHIM message overrides)
        config = read_config(config_overrides)

        # Validate required config - need DHIS2 creds unless using CSV mapping only
        # (CSV mapping still needs DHIS2 for events fetching unless events in state)
        error = validate_config(config, require_dhis2_creds=True)
        if error:
            error_result = {'error': 'Missing configuration', 'message': error}
            return error_result, 1, 400

        # Correlation ID from incoming request (passed via config override)
        correlation_id = config.get('correlation_id', '') or ''
        if correlation_id:
            logger.info(f"Starting mediation run (correlation_id={correlation_id})")

        # Delivery mode: 'mediator' (default, sync log + OpenHIM channel) or
        # 'openfn' (deliver=false, returns transformed events without delivery).
        # The request-level 'deliver' override takes precedence.
        delivery_mode = config.get('delivery_mode', 'mediator')
        deliver = config.get('deliver', delivery_mode == 'mediator')

        # Initialize DHIS2 client from config (supports Basic Auth, PAT, or OpenHIM-passed creds)
        client = DHIS2Client.from_config(config, timeout=config.get('dhis2_timeout', 120))

        # Resolve the org unit mapping. When MAPPING_CSV_PATH is configured the
        # CSV is the only source - DHIS2 organisationUnits is never queried.
        attr_map, mapping_source = resolve_attribute_map(client, config)
        logger.info(f"Resolved {len(attr_map)} org unit mappings from {mapping_source}")

        # Resolve the CEC attribute mapping from DHIS2. CEC is independent of
        # the orgUnit CSV mapping, so it is still resolved when MAPPING_CSV_PATH
        # is configured.
        transform_cec = config.get('transform_cec', True)
        if transform_cec:
            cec_map, cec_source = resolve_cec_map(client, config)
            logger.info(f"Resolved {len(cec_map)} CEC mappings from {cec_source} (transform_cec={transform_cec})")
        else:
            cec_map = {}
            cec_source = 'disabled'
            logger.info("CEC resolution disabled (transform_cec=false)")

        # Resolve DataElement mapping from CSV (Phase 6)
        transform_dataelements = config.get('transform_dataelements', True)
        dataelement_map, de_source = resolve_dataelement_map(config)
        logger.info(f"Resolved {len(dataelement_map)} DataElement mappings from {de_source} (transform_dataelements={transform_dataelements})")

        # Resolve Option mapping from CSV (Phase 6)
        transform_options = config.get('transform_options', True)
        option_map, opt_source = resolve_option_map(config)
        logger.info(f"Resolved {len(option_map)} Option mappings from {opt_source} (transform_options={transform_options})")

        # Fetch events from DHIS2 - use EVENT_QUERY_DEFAULT if set, otherwise fall back to EVENTS_QUERY_PARAMS
        query_params = config.get('event_query_default') or config.get('events_query_params')
        program_stages = config.get('program_stages', [])
        events = fetch_events(client, query_params, config.get('page_size', '1000'), program_stages)

        # Input validation (if enabled)
        validate_input = config.get('validate_input', False)
        if validate_input:
            validation_pipeline = create_validators_from_config(config)
            logger.info("Running input validation on fetched events")
            validation_errors = 0
            for event in events:
                validation_result = validation_pipeline.validate(event)
                if not validation_result.is_valid:
                    validation_errors += 1
                    for error in validation_result.errors:
                        logger.warning(f"Input validation error for event {event.get('event')}: {error}")
            if validation_errors > 0:
                logger.warning(f"Input validation completed with {validation_errors} events having errors")
            if validation_errors > 0 and config.get('validation_strict', False):
                error_result = {
                    'error': 'Input validation failed',
                    'message': f'{validation_errors} events failed validation'
                }
                logger.error("Input validation failed in strict mode")
                return error_result, 1, 422

        # Capture original orgUnit UIDs before transformation (needed for sync log)
        original_org_units = {event.get('event'): event.get('orgUnit') for event in events}

        # Transform events (orgUnit replacement + CEC attachment)
        result = transform_events(events, attr_map, cec_map=cec_map, transform_cec=transform_cec)

        # Transform data element IDs and option codes in dataValues (Phase 6)
        de_result = transform_data_values(
            result['events'],
            dataelement_map=dataelement_map,
            option_map=option_map,
            transform_dataelements=transform_dataelements,
            transform_options=transform_options
        )
        result['events'] = de_result['events']
        result['metadata'].update(de_result['metadata'])

        # Output validation (if enabled)
        validate_output = config.get('validate_output', False)
        if validate_output:
            validation_pipeline = create_validators_from_config(config)
            logger.info("Running output validation on transformed events")
            validation_errors = 0
            for event in result['events']:
                validation_result = validation_pipeline.validate(event)
                if not validation_result.is_valid:
                    validation_errors += 1
                    for error in validation_result.errors:
                        logger.warning(f"Output validation error for event {event.get('event')}: {error}")
            if validation_errors > 0:
                logger.warning(f"Output validation completed with {validation_errors} events having errors")
            if validation_errors > 0 and config.get('validation_strict', False):
                error_result = {
                    'error': 'Output validation failed',
                    'message': f'{validation_errors} events failed validation'
                }
                logger.error("Output validation failed in strict mode")
                return error_result, 1, 422

        # Add source_ref to every transformed event for idempotency/upsert.
        # Natural key for tracker events is event:{eventUID}.
        for event in result['events']:
            event_uid = event.get('event')
            if event_uid:
                event['source_ref'] = f"event:{event_uid}"

        # When deliver=false (OpenFn mode), skip sync log and delivery entirely.
        # Return transformed events with metadata so OpenFn can page and load.
        if not deliver:
            version_info = get_version_info()
            result['metadata']['delivered'] = False
            result['metadata']['delivery_mode'] = 'openfn'
            result['metadata']['correlation_id'] = correlation_id
            result['metadata']['mapping_version'] = version_info['mapping_hashes']
            logger.info(
                f"deliver=false: returning {len(result['events'])} transformed events "
                f"(correlation_id={correlation_id})"
            )
            return result, 0, 200

        # --- Sync Log Integration ---
        sync_manager = create_sync_log_manager(config)
        target_system_name = config.get('target_system_name', 'SIGEC-BUNEC')
        sync_confirmation_mode = config.get('sync_confirmation_mode', 'dhis2_get')
        target_system_channel = config.get('target_system_channel', '')

        synced_count = 0
        skipped_count = 0
        failed_count = 0

        # Process each transformed event for sync logging
        for event in result['events']:
            event_uid = event.get('event')
            org_unit_uid = original_org_units.get(event_uid, event.get('orgUnit'))

            # 1. Check for duplicate
            existing = sync_manager.check_duplicate(event, org_unit_uid)

            if existing and existing['status'] in ('synced', 'pending'):
                # Duplicate detected - resolve action
                action = sync_manager.resolve_duplicate_action(event, existing)

                if action == 'skip':
                    logger.info(f"Skipping duplicate event {event_uid}")
                    skipped_count += 1
                    continue
                elif action == 'force':
                    logger.info(f"Force sync for event {event_uid}")
                    # Continue to sync without checking

            # 2. Log sync attempt
            log_id = sync_manager.log_sync_attempt(
                event=event,
                org_unit_uid=org_unit_uid,
                target_system=target_system_name,
                request_payload=event,
                status='pending'
            )

            # 3. Confirm sync based on mode
            if sync_confirmation_mode == 'dhis2_get':
                # Sync confirmed by successful DHIS2 GET (events fetched = 200 OK)
                # The fact that we got here means fetch_events succeeded (200 OK)
                sync_manager.update_sync_result(log_id, 200, 'Events fetched from DHIS2')
                synced_count += 1
                logger.info(f"Event {event_uid} synced (DHIS2 GET 200 OK)")
            else:
                # Legacy mode: sync confirmed only on target system POST 200 OK
                # This requires TARGET_SYSTEM_URL to be configured
                target_url = config.get('target_system_url', '')
                if target_url:
                    # In legacy mode, we would POST to target system
                    # But mediator should not make direct HTTP calls
                    # Instead, we log that target POST is needed
                    logger.warning(
                        f"Legacy sync_confirmation_mode=target_post requires direct POST to target. "
                        f"Use OpenHIM channel routing instead. Event {event_uid} marked pending."
                    )
                    sync_manager.update_sync_result(
                        log_id, 0, '',
                        'Legacy mode: target POST required but mediator uses OpenHIM channel routing'
                    )
                    failed_count += 1
                else:
                    logger.error(
                        f"Legacy sync_confirmation_mode=target_post but TARGET_SYSTEM_URL not configured. "
                        f"Event {event_uid} failed."
                    )
                    sync_manager.update_sync_result(
                        log_id, 0, '',
                        'TARGET_SYSTEM_URL not configured for legacy target_post mode'
                    )
                    failed_count += 1

        # Add sync metadata to result
        result['metadata']['syncedCount'] = synced_count
        result['metadata']['skippedCount'] = skipped_count
        result['metadata']['failedCount'] = failed_count
        result['metadata']['syncStats'] = sync_manager.get_sync_stats()
        result['metadata']['syncConfirmationMode'] = sync_confirmation_mode
        result['metadata']['cecReplacedCount'] = result['metadata'].get('cecReplacedCount', 0)
        result['metadata']['cecMissingCount'] = result['metadata'].get('cecMissingCount', 0)
        result['metadata']['cecTransformEnabled'] = transform_cec
        result['metadata']['delivered'] = True
        result['metadata']['delivery_mode'] = 'mediator'
        result['metadata']['correlation_id'] = correlation_id
        version_info = get_version_info()
        result['metadata']['mapping_version'] = version_info['mapping_hashes']

        # Add OpenHIM channel routing info for target system
        if target_system_channel:
            result['metadata']['targetSystemChannel'] = target_system_channel
            logger.info(f"Target system channel configured: {target_system_channel}")

        logger.info(f"Transformation complete: replaced={result['metadata']['replacedCount']}, "
                    f"missing={result['metadata']['missingCount']}, "
                    f"synced={synced_count}, skipped={skipped_count}, failed={failed_count}")
        return result, 0, 200

    except MappingConfigurationError as e:
        error_result = {
            'error': 'Mapping configuration error',
            'message': str(e)
        }
        logger.exception("Mapping configuration error")
        return error_result, 1, 422

    except requests.exceptions.RequestException as e:
        error_result = {
            'error': 'Upstream DHIS2 error',
            'message': str(e)
        }
        logger.exception("Upstream DHIS2 request failed")
        return error_result, 1, 502

    except Exception as e:
        error_result = {
            'error': 'Internal error',
            'message': str(e)
        }
        logger.exception("Unexpected error")
        return error_result, 1, 500


def fetch_events(client: DHIS2Client, query_params: str, page_size: str = '1000',
                 program_stages: list = None) -> list:
    """
    Fetch events from DHIS2 with given query parameters.

    Args:
        client: DHIS2Client instance
        query_params: Base query parameters (without programStage)
        page_size: Page size for the request
        program_stages: Optional list of programStage IDs. If provided, fetches
            events for each programStage and combines results. If not provided,
            uses programStage from query_params (backward compatibility).
    """
    # Parse base query params (without programStage)
    base_params = {}
    if query_params:
        for pair in query_params.split('&'):
            if '=' in pair:
                k, v = pair.split('=', 1)
                if k != 'programStage':  # Skip programStage from base params
                    base_params[k] = v

    # Ensure we get the orgUnit field in response
    if 'fields' not in base_params:
        base_params['fields'] = 'event,orgUnit,program,programStage,dataValues,status,created,lastUpdated'
    elif 'orgUnit' not in base_params['fields']:
        base_params['fields'] += ',orgUnit'

    # DHIS2 ignores paging=false - pageSize controls the number of results
    base_params['paging'] = 'false'
    base_params['pageSize'] = page_size

    # Determine program stages to fetch
    stages = program_stages or []
    if not stages:
        # Backward compatibility: extract programStage from query_params
        if query_params:
            for pair in query_params.split('&'):
                if '=' in pair:
                    k, v = pair.split('=', 1)
                    if k == 'programStage':
                        stages.append(v)

    if not stages:
        logger.warning("No programStage specified, fetching without programStage filter")
        stages = [None]

    all_events = []
    for stage in stages:
        params = base_params.copy()
        if stage:
            params['programStage'] = stage
            logger.info(f"Fetching events for programStage={stage}")
        else:
            logger.info("Fetching events (no programStage filter)")

        try:
            result = client.get('tracker/events', params=params)
            # The tracker API returns "instances"; the classic API returns "events"
            events = result.get('instances') or result.get('events') or []
            logger.info(f"Fetched {len(events)} events for programStage={stage}")
            all_events.extend(events)
        except Exception as e:
            logger.error(f"Failed to fetch events for programStage={stage}: {e}")
            raise

    logger.info(f"Total events fetched across all programStages: {len(all_events)}")
    return all_events


def run_openhim_mediator() -> int:
    """
    Main entry point for OpenHIM mediator.

    Reads message from stdin, runs mediator, returns exit code.
    """
    # Read incoming message (may contain config overrides)
    message = read_message()
    config_overrides = message.get('config', {}) if message else {}

    return run_mediator(config_overrides)
