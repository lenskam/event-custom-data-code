"""
Core module for event-custom-data-code mediator.

Provides reusable components for DHIS2 event transformation.
"""

from .config import read_config
from .dhis2_client import DHIS2Client
from .mapping import (
    load_csv_mapping,
    fetch_orgunit_attribute_map,
    resolve_attribute_map,
    resolve_dataelement_map,
    resolve_option_map,
    MappingConfigurationError,
)
from .transformer import transform_events
from .sync_log import SyncLogManager, create_sync_log_manager
from .target_client import TargetSystemClient, send_to_target_system
from .validation import (
    SchemaValidator,
    DataQualityValidator,
    CrossFieldValidator,
    CustomValidator,
    ValidationPipeline,
    ValidationResult,
    load_validation_rules,
    create_validators_from_config,
)
from .db_mapping import (
    DBMappingConfig,
    DBMappingResolver,
    DBMappingError,
    resolve_db_mapping,
)
from .attribute_import import (
    AttributeImportConfig,
    AttributeImporter,
    AttributeImportError,
    ImportResult,
    main as attribute_import_main,
)
from .rule_parser import (
    parse_condition,
    evaluate_condition,
    load_rules_from_excel,
    get_rules_for_form,
    validate_event,
    load_dataelement_mapping_from_excel,
    load_option_mapping_from_excel,
    generate_csv_mappings,
    detect_form_type,
    get_data_elements_from_event,
    validate_mappings_against_dhis2,
)

__all__ = [
    'read_config',
    'DHIS2Client',
    'load_csv_mapping',
    'fetch_orgunit_attribute_map',
    'resolve_attribute_map',
    'resolve_dataelement_map',
    'resolve_option_map',
    'MappingConfigurationError',
    'transform_events',
    'SyncLogManager',
    'create_sync_log_manager',
    'TargetSystemClient',
    'send_to_target_system',
    'SchemaValidator',
    'DataQualityValidator',
    'CrossFieldValidator',
    'CustomValidator',
    'ValidationPipeline',
    'ValidationResult',
    'load_validation_rules',
    'create_validators_from_config',
    'DBMappingConfig',
    'DBMappingResolver',
    'DBMappingError',
    'resolve_db_mapping',
    'AttributeImportConfig',
    'AttributeImporter',
    'AttributeImportError',
    'ImportResult',
    'attribute_import_main',
    'parse_condition',
    'evaluate_condition',
    'load_rules_from_excel',
    'get_rules_for_form',
    'validate_event',
    'load_dataelement_mapping_from_excel',
    'load_option_mapping_from_excel',
    'generate_csv_mappings',
    'detect_form_type',
    'get_data_elements_from_event',
    'validate_mappings_against_dhis2',
]