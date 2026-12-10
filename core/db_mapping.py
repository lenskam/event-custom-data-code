"""
Database mapping module for event-custom-data-code mediator.

Provides generic database mapping resolution for orgUnits, DataElements, and Options.
Supports SQLite, PostgreSQL, MySQL via SQLAlchemy or native drivers.
"""

import logging
from dataclasses import dataclass
from typing import Dict, Any, Optional, Tuple

logger = logging.getLogger(__name__)


class DBMappingError(Exception):
    """Raised when database mapping resolution fails."""
    pass


@dataclass
class DBMappingConfig:
    """Configuration for database mapping resolution."""
    db_url: str
    query: str
    uid_column: str = "uid"
    code_column: str = "code"
    params: Optional[Dict[str, Any]] = None

    def __post_init__(self):
        if self.params is None:
            self.params = {}


class DBMappingResolver:
    """Resolves mappings from a database query."""

    def __init__(self, config: DBMappingConfig):
        self.config = config
        self._engine = None

    def _get_engine(self):
        """Get or create SQLAlchemy engine."""
        if self._engine is None:
            try:
                from sqlalchemy import create_engine
                self._engine = create_engine(self.config.db_url)
            except ImportError:
                raise DBMappingError(
                    "SQLAlchemy is required for database mapping. "
                    "Install with: pip install sqlalchemy"
                )
            except Exception as e:
                raise DBMappingError(f"Failed to create database engine: {e}")
        return self._engine

    def resolve(self) -> Dict[str, str]:
        """
        Execute the query and build the mapping dictionary.

        Returns:
            Dict mapping uid_column -> code_column
        """
        engine = self._get_engine()

        try:
            with engine.connect() as conn:
                from sqlalchemy import text
                result = conn.execute(text(self.config.query), self.config.params)

                mapping = {}
                for row in result:
                    # Handle both tuple and dict-like rows
                    if hasattr(row, '_mapping'):  # SQLAlchemy 2.0+
                        uid = row._mapping.get(self.config.uid_column)
                        code = row._mapping.get(self.config.code_column)
                    elif hasattr(row, 'keys'):  # RowProxy or similar
                        uid = row.get(self.config.uid_column)
                        code = row.get(self.config.code_column)
                    else:  # Tuple
                        # Assume first column is uid, second is code
                        uid = row[0] if len(row) > 0 else None
                        code = row[1] if len(row) > 1 else None

                    if uid is not None and code is not None:
                        uid_str = str(uid).strip()
                        code_str = str(code).strip()
                        if uid_str and code_str:
                            mapping[uid_str] = code_str

                logger.info(f"Loaded {len(mapping)} mappings from database")
                return mapping

        except Exception as e:
            logger.error(f"Failed to execute mapping query: {e}")
            raise DBMappingError(f"Database query failed: {e}")

    def close(self):
        """Close the database engine."""
        if self._engine:
            self._engine.dispose()
            self._engine = None


def _get_query_for_type(config: Dict[str, Any], mapping_type: str) -> Optional[str]:
    """Get the query for a specific mapping type."""
    query_key = f'mapping_db_query_{mapping_type}'
    return config.get(query_key)


def _get_columns(config: Dict[str, Any]) -> Tuple[str, str]:
    """Get uid and code column names from config."""
    uid_col = config.get('mapping_db_uid_col', 'uid')
    code_col = config.get('mapping_db_code_col', 'code')
    return uid_col, code_col


def resolve_db_mapping(config: Dict[str, Any], mapping_type: str) -> Tuple[Dict[str, str], str]:
    """
    Resolve a mapping from database.

    Args:
        config: Configuration dictionary
        mapping_type: One of 'orgunit', 'dataelement', 'option', 'cec'

    Returns:
        Tuple of (mapping_dict, source) where source is 'db' or 'none'
    """
    db_url = (config.get('mapping_db_url') or '').strip()
    if not db_url:
        return {}, 'none'

    query = _get_query_for_type(config, mapping_type)
    if not query:
        logger.warning(f"No query configured for {mapping_type} mapping (key: mapping_db_query_{mapping_type})")
        return {}, 'none'

    uid_col, code_col = _get_columns(config)

    db_config = DBMappingConfig(
        db_url=db_url,
        query=query,
        uid_column=uid_col,
        code_column=code_col
    )

    resolver = DBMappingResolver(db_config)
    try:
        result = resolver.resolve()
        return result, 'db'
    finally:
        resolver.close()


# --- Integration with existing mapping module ---

def resolve_db_mapping_integrated(
    config: Dict[str, Any],
    mapping_type: str,
    csv_loader_func,
    csv_config_keys: Dict[str, str]
) -> Tuple[Dict[str, str], str]:
    """
    Resolve mapping with priority: CSV > DB > DHIS2 (for orgunit) or CSV > DB (for others).

    Args:
        config: Configuration dictionary
        mapping_type: 'orgunit', 'dataelement', 'option'
        csv_loader_func: Function to load CSV mapping (e.g., load_csv_mapping)
        csv_config_keys: Dict with keys 'csv_path', 'delimiter', 'uid_col', 'code_col'
            mapping to config keys

    Returns:
        Tuple of (mapping_dict, source) where source is 'csv', 'db', 'dhis2', or 'none'
    """
    # 1. Try CSV first (existing behavior)
    csv_path = (config.get(csv_config_keys['csv_path']) or '').strip()
    if csv_path:
        try:
            csv_config = {
                'mapping_csv_path': csv_path,
                'mapping_csv_delimiter': config.get(csv_config_keys['delimiter'], ','),
                'mapping_csv_uid_col': config.get(csv_config_keys['uid_col'], 'orgUnit_uid'),
                'mapping_csv_code_col': config.get(csv_config_keys['code_col'], 'custom_code'),
            }
            result = csv_loader_func(csv_config)
            logger.info(f"Using CSV mapping for {mapping_type} ({csv_path})")
            return result, 'csv'
        except Exception as e:
            logger.error(f"CSV mapping failed for {mapping_type}: {e}")
            # Don't fall back silently - re-raise
            raise

    # 2. Try DB
    db_result, db_source = resolve_db_mapping(config, mapping_type)
    if db_result:
        logger.info(f"Using DB mapping for {mapping_type}")
        return db_result, 'db'

    # 3. For orgunit, would fall back to DHIS2 (handled by caller)
    # For dataelement/option, no DHIS2 fallback
    return {}, 'none' if mapping_type != 'orgunit' else 'dhis2'