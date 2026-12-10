"""
DHIS2 attribute import module for event-custom-data-code mediator.

Provides functionality to import/update custom attributes on DHIS2 metadata:
- OrgUnits (mandatory)
- DataElements (optional)
- Options/OptionSets (optional)

Supports CSV and database sources, with idempotent updates and dry-run mode.
"""

import csv
import logging
import sys
from dataclasses import dataclass, field
from typing import Dict, Any, List, Optional, Tuple

from .dhis2_client import DHIS2Client
from .db_mapping import resolve_db_mapping
from .mapping import load_csv_mapping, MappingConfigurationError

logger = logging.getLogger(__name__)


class AttributeImportError(Exception):
    """Raised when attribute import fails."""
    pass


@dataclass
class AttributeImportConfig:
    """Configuration for attribute import."""
    metadata_type: str  # 'orgunit', 'dataelement', 'option'
    attribute_code: str  # The attribute code to update (e.g., 'code_bunec', 'sigec_id')
    value_source: str  # 'csv' or 'db'
    # CSV options
    csv_path: str = ""
    csv_delimiter: str = ","
    uid_column: str = "uid"
    value_column: str = "code"
    # DB options
    db_url: str = ""
    db_query: str = ""
    # Import options
    batch_size: int = 50
    dry_run: bool = True

    def __post_init__(self):
        valid_types = {'orgunit', 'dataelement', 'option'}
        if self.metadata_type not in valid_types:
            raise AttributeImportError(
                f"Invalid metadata_type: '{self.metadata_type}'. "
                f"Must be one of: {', '.join(valid_types)}"
            )

        valid_sources = {'csv', 'db'}
        if self.value_source not in valid_sources:
            raise AttributeImportError(
                f"Invalid value_source: '{self.value_source}'. "
                f"Must be one of: {', '.join(valid_sources)}"
            )


@dataclass
class ImportResult:
    """Result of an attribute import operation."""
    processed: int = 0
    updated: int = 0
    skipped: int = 0
    errors: int = 0
    error_details: List[str] = field(default_factory=list)

    def add_error(self, detail: str):
        self.errors += 1
        self.error_details.append(detail)


class AttributeImporter:
    """Imports/updates custom attributes on DHIS2 metadata."""

    ENDPOINT_MAP = {
        'orgunit': 'organisationUnits',
        'dataelement': 'dataElements',
        'option': 'options',
    }

    ID_FIELD_MAP = {
        'orgunit': 'id',
        'dataelement': 'id',
        'option': 'code',  # Options use 'code' as identifier
    }

    def __init__(self, config: AttributeImportConfig, client: DHIS2Client):
        self.config = config
        self.client = client
        self.endpoint = self.ENDPOINT_MAP[config.metadata_type]
        self.id_field = self.ID_FIELD_MAP[config.metadata_type]

    def import_attributes(self, dry_run: Optional[bool] = None) -> ImportResult:
        """
        Import attributes from source to DHIS2.

        Args:
            dry_run: If True, only simulate. If None, uses config.dry_run.

        Returns:
            ImportResult with statistics
        """
        if dry_run is None:
            dry_run = self.config.dry_run

        result = ImportResult()

        # 1. Load values from source
        values_map = self._load_values()
        if not values_map:
            logger.warning("No values loaded from source")
            return result

        logger.info(f"Loaded {len(values_map)} values from {self.config.value_source}")

        # 2. Fetch existing metadata from DHIS2
        existing_metadata = self._fetch_existing_metadata(list(values_map.keys()))
        if not existing_metadata:
            logger.warning("No matching metadata found in DHIS2")
            # Still process - might be creating new attributes
            existing_metadata = {}

        # 3. Process in batches
        items = list(values_map.items())
        for i in range(0, len(items), self.config.batch_size):
            batch = items[i:i + self.config.batch_size]
            self._process_batch(batch, existing_metadata, dry_run, result)

        logger.info(
            f"Import complete: processed={result.processed}, "
            f"updated={result.updated}, skipped={result.skipped}, "
            f"errors={result.errors}"
        )
        return result

    def _load_values(self) -> Dict[str, str]:
        """Load UID -> value mapping from CSV or DB."""
        if self.config.value_source == 'csv':
            return self._load_from_csv()
        elif self.config.value_source == 'db':
            return self._load_from_db()
        return {}

    def _load_from_csv(self) -> Dict[str, str]:
        """Load values from CSV file."""
        if not self.config.csv_path:
            raise AttributeImportError("csv_path is required for CSV source")

        csv_config = {
            'mapping_csv_path': self.config.csv_path,
            'mapping_csv_delimiter': self.config.csv_delimiter,
            'mapping_csv_uid_col': self.config.uid_column,
            'mapping_csv_code_col': self.config.value_column,
        }

        try:
            return load_csv_mapping(csv_config)
        except MappingConfigurationError as e:
            raise AttributeImportError(f"CSV mapping error: {e}")

    def _load_from_db(self) -> Dict[str, str]:
        """Load values from database."""
        if not self.config.db_url or not self.config.db_query:
            raise AttributeImportError("db_url and db_query are required for DB source")

        config = {
            'mapping_db_url': self.config.db_url,
            f'mapping_db_query_{self.config.metadata_type}': self.config.db_query,
            'mapping_db_uid_col': self.config.uid_column,
            'mapping_db_code_col': self.config.value_column,
        }

        values_map, source = resolve_db_mapping(config, self.config.metadata_type)
        if source != 'db':
            logger.warning("DB mapping returned no results")
        return values_map

    def _fetch_existing_metadata(self, uids: List[str]) -> Dict[str, Dict]:
        """Fetch existing metadata objects from DHIS2."""
        if not uids:
            return {}

        # Build filter for multiple IDs
        id_filter = ','.join(uids)
        filter_str = f'{self.id_field}:in:[{id_filter}]'

        try:
            result = self.client.get(self.endpoint, params={
                'filter': filter_str,
                'fields': f'{self.id_field},attributeValues[attribute,value]',
                'paging': 'false'
            })

            metadata_list = result.get(self.endpoint, [])
            metadata_map = {}
            for item in metadata_list:
                key = item.get(self.id_field)
                if key:
                    metadata_map[key] = item
            return metadata_map

        except Exception as e:
            logger.error(f"Failed to fetch existing metadata: {e}")
            return {}

    def _process_batch(
        self,
        batch: List[Tuple[str, str]],
        existing_metadata: Dict[str, Dict],
        dry_run: bool,
        result: ImportResult
    ) -> None:
        """Process a batch of UID -> value pairs."""
        for uid, new_value in batch:
            result.processed += 1

            try:
                existing = existing_metadata.get(uid)
                if existing is None:
                    logger.warning(f"Metadata {uid} not found in DHIS2, skipping")
                    result.skipped += 1
                    continue

                # Check current attribute value
                current_value = self._get_current_attribute_value(existing)
                if current_value == new_value:
                    logger.debug(f"Value unchanged for {uid}, skipping")
                    result.skipped += 1
                    continue

                if dry_run:
                    logger.info(f"[DRY RUN] Would update {uid}: '{current_value}' -> '{new_value}'")
                    result.skipped += 1  # Count as skipped in dry run
                    continue

                # Perform the update
                self._update_attribute(uid, existing, new_value)
                logger.info(f"Updated {uid}: '{current_value}' -> '{new_value}'")
                result.updated += 1

            except Exception as e:
                error_msg = f"Failed to update {uid}: {e}"
                logger.error(error_msg)
                result.add_error(error_msg)

    def _get_current_attribute_value(self, metadata: Dict) -> Optional[str]:
        """Extract current attribute value from metadata object."""
        attr_values = metadata.get('attributeValues', [])
        for av in attr_values:
            attr = av.get('attribute', {})
            if attr.get('code') == self.config.attribute_code:
                return av.get('value')
        return None

    def _update_attribute(self, uid: str, existing: Dict, new_value: str) -> None:
        """Update attribute value on DHIS2 metadata object."""
        # Build payload with all existing attribute values + updated one
        attr_values = existing.get('attributeValues', [])

        # Find and update or add the attribute
        found = False
        for av in attr_values:
            attr = av.get('attribute', {})
            if attr.get('code') == self.config.attribute_code:
                av['value'] = new_value
                found = True
                break

        if not found:
            attr_values.append({
                'attribute': self.config.attribute_code,
                'value': new_value
            })

        payload = {self.id_field: uid, 'attributeValues': attr_values}

        # Use PUT for full object update
        self.client.put_metadata(self.endpoint, uid, payload)


# --- CLI Entry Point ---

def main() -> int:
    """CLI entry point for attribute import."""
    import argparse

    parser = argparse.ArgumentParser(
        description="Import custom attributes to DHIS2 metadata"
    )
    parser.add_argument(
        '--type', required=True,
        choices=['orgunit', 'dataelement', 'option'],
        help='Metadata type to update'
    )
    parser.add_argument(
        '--attribute', required=True,
        help='Attribute code to update (e.g., code_bunec)'
    )
    parser.add_argument(
        '--source', required=True,
        choices=['csv', 'db'],
        help='Value source'
    )
    parser.add_argument('--csv', dest='csv_path', help='CSV file path')
    parser.add_argument('--csv-delimiter', default=',', help='CSV delimiter')
    parser.add_argument('--uid-column', default='uid', help='UID column name')
    parser.add_argument('--value-column', default='code', help='Value column name')
    parser.add_argument('--db-url', help='Database URL (SQLAlchemy format)')
    parser.add_argument('--db-query', help='Database query')
    parser.add_argument('--batch-size', type=int, default=50, help='Batch size')
    parser.add_argument('--dry-run', action='store_true', help='Dry run mode')

    args = parser.parse_args()

    # Validate required args based on source
    if args.source == 'csv' and not args.csv_path:
        parser.error("--csv is required when --source=csv")
    if args.source == 'db' and (not args.db_url or not args.db_query):
        parser.error("--db-url and --db-query are required when --source=db")

    # Load config from environment for DHIS2 credentials
    from .config import read_config, load_dotenv
    load_dotenv()  # Load .env file
    config = read_config()

    try:
        client = DHIS2Client.from_config(config)
    except Exception as e:
        logger.error(f"Failed to create DHIS2 client: {e}")
        return 1

    import_config = AttributeImportConfig(
        metadata_type=args.type,
        attribute_code=args.attribute,
        value_source=args.source,
        csv_path=args.csv_path or "",
        csv_delimiter=args.csv_delimiter,
        uid_column=args.uid_column,
        value_column=args.value_column,
        db_url=args.db_url or "",
        db_query=args.db_query or "",
        batch_size=args.batch_size,
        dry_run=args.dry_run
    )

    importer = AttributeImporter(import_config, client)
    result = importer.import_attributes(dry_run=args.dry_run)

    print(f"Processed: {result.processed}")
    print(f"Updated: {result.updated}")
    print(f"Skipped: {result.skipped}")
    print(f"Errors: {result.errors}")

    if result.error_details:
        for error in result.error_details:
            print(f"  ERROR: {error}", file=sys.stderr)

    return 0 if result.errors == 0 else 1


if __name__ == '__main__':
    sys.exit(main())