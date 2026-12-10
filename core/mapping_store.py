"""
Versioned mapping store (atomic CSV swap, sha256, history, rollback, validation).

Each upload becomes an atomic replacement with a sha256 hash and a history
row in SQLite. Validation checks columns, duplicate UIDs and the BUNEC code
pattern. The previous version is kept so it can be rolled back.

CSV files live under <mappings_dir>/versions/<mapping_type>/<version_id>.csv,
and the active copy is mirrored at <mappings_dir>/<mapping_type>_mapping.csv
(which core.mapping.py reads via MAPPING_CSV_PATH).
"""

import csv
import hashlib
import io
import os
import re
import sqlite3
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional, Tuple

# Expected (uid_column, code_column) per mapping type.
_MAPPING_COLUMNS = {
    'orgunit': ('orgunit_uid', 'custom_code'),
    'dataelement': ('dhis2_id', 'sigec_id'),
    'option': ('dhis2_option_code', 'sigec_option_code'),
}

# BUNEC codes are uppercase alphanumeric, starting with a letter, min 3 chars
# (e.g. LTYASO001, SUZOND001, OUFUMA001).
_BUNEC_PATTERN = re.compile(r'^[A-Z][A-Z0-9]{2,}$')


class MappingStoreError(Exception):
    """Raised when the mapping store cannot complete an operation."""


def _connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def _ensure_table(db_path: str) -> None:
    with _connect(db_path) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS mapping_versions (
                version_id TEXT PRIMARY KEY,
                mapping_type TEXT NOT NULL,
                filename TEXT NOT NULL,
                sha256 TEXT NOT NULL,
                created_at TIMESTAMP NOT NULL,
                created_by TEXT NOT NULL,
                is_active INTEGER NOT NULL DEFAULT 0
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_mapping_versions_type
            ON mapping_versions(mapping_type, is_active)
        """)
        conn.commit()


def compute_sha256(content: bytes) -> str:
    """Return the sha256 hex digest of content."""
    return hashlib.sha256(content).hexdigest()


def _expected_columns(mapping_type: str) -> Optional[Tuple[str, str]]:
    return _MAPPING_COLUMNS.get(mapping_type)


def validate_mapping_content(mapping_type: str, content: str) -> List[str]:
    """
    Validate mapping CSV content.

    Returns a list of human-readable error messages (empty when valid).
    """
    errors: List[str] = []

    if not content or not content.strip():
        errors.append(f"Mapping content for '{mapping_type}' is empty")
        return errors

    columns = _expected_columns(mapping_type)
    if columns is None:
        errors.append(f"Unknown mapping type '{mapping_type}'")
        return errors

    uid_col, code_col = columns

    try:
        reader = csv.DictReader(io.StringIO(content))
    except csv.Error as e:
        errors.append(f"Invalid CSV for '{mapping_type}': {e}")
        return errors

    if reader.fieldnames is None:
        errors.append(f"Mapping CSV for '{mapping_type}' has no header")
        return errors

    header_lookup = {
        (field or '').strip().lower(): field for field in reader.fieldnames if field
    }
    resolved_uid = header_lookup.get(uid_col.lower())
    resolved_code = header_lookup.get(code_col.lower())

    missing = []
    if resolved_uid is None:
        missing.append(uid_col)
    if resolved_code is None:
        missing.append(code_col)
    if missing:
        errors.append(
            f"Missing column(s) for '{mapping_type}': {', '.join(missing)}. "
            f"Found: {', '.join(str(f) for f in reader.fieldnames)}"
        )
        return errors

    seen_uids = set()
    row_number = 0
    for row in reader:
        row_number += 1
        uid = (row.get(resolved_uid) or '').strip()
        code = (row.get(resolved_code) or '').strip()

        if not uid or not code:
            errors.append(f"Row {row_number}: empty {uid_col} or {code_col}")
            continue

        if uid in seen_uids:
            errors.append(f"Row {row_number}: duplicate {uid_col} '{uid}'")
        seen_uids.add(uid)

        if not _BUNEC_PATTERN.match(code):
            errors.append(
                f"Row {row_number}: {code_col} '{code}' does not match BUNEC pattern"
            )

    if not seen_uids:
        errors.append(f"Mapping CSV for '{mapping_type}' contains no usable rows")

    return errors


def _version_id(mapping_type: str, content: bytes) -> str:
    ts = datetime.now(timezone.utc).strftime('%Y%m%d_%H%M%S_%f')
    sha8 = compute_sha256(content)[:8]
    return f"{mapping_type}_{ts}_{sha8}"


def _versioned_dir(mappings_dir: str, mapping_type: str) -> str:
    return os.path.join(mappings_dir, 'versions', mapping_type)


def _active_path(mappings_dir: str, mapping_type: str) -> str:
    return os.path.join(mappings_dir, f"{mapping_type}_mapping.csv")


def _write_file_atomic(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp_path = f"{path}.tmp"
    with open(tmp_path, 'w', encoding='utf-8', newline='') as f:
        f.write(content)
    os.replace(tmp_path, path)


def upload_mapping(
    db_path: str,
    mappings_dir: str,
    mapping_type: str,
    filename: str,
    content: str,
    created_by: str,
) -> str:
    """
    Upload a new mapping version.

    Validates content, writes the CSV atomically, records the version, and
    marks it active (deactivating the previous version). Returns version_id.
    """
    errors = validate_mapping_content(mapping_type, content)
    if errors:
        raise MappingStoreError(
            f"Invalid mapping content for '{mapping_type}': " + "; ".join(errors)
        )

    content_bytes = content.encode('utf-8')
    version_id = _version_id(mapping_type, content_bytes)
    sha = compute_sha256(content_bytes)
    now = datetime.now(timezone.utc).isoformat()

    _ensure_table(db_path)

    versioned_path = os.path.join(_versioned_dir(mappings_dir, mapping_type), f"{version_id}.csv")
    _write_file_atomic(versioned_path, content)

    # Mirror to the active path read by core.mapping.py
    _write_file_atomic(_active_path(mappings_dir, mapping_type), content)

    with _connect(db_path) as conn:
        conn.execute("UPDATE mapping_versions SET is_active = 0 WHERE mapping_type = ?", (mapping_type,))
        conn.execute(
            """
            INSERT INTO mapping_versions
            (version_id, mapping_type, filename, sha256, created_at, created_by, is_active)
            VALUES (?, ?, ?, ?, ?, ?, 1)
            """,
            (version_id, mapping_type, filename, sha, now, created_by),
        )
        conn.commit()

    return version_id


def get_active_version(db_path: str, mapping_type: str) -> Optional[Dict[str, Any]]:
    """Return the active version row for a mapping type, or None."""
    _ensure_table(db_path)
    with _connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT version_id, mapping_type, filename, sha256, created_at,
                   created_by, is_active
            FROM mapping_versions
            WHERE mapping_type = ? AND is_active = 1
            ORDER BY created_at DESC, version_id DESC
            LIMIT 1
            """,
            (mapping_type,),
        ).fetchone()
    return dict(row) if row is not None else None


def list_versions(db_path: str, mapping_type: str) -> List[Dict[str, Any]]:
    """Return all versions for a mapping type, newest first."""
    _ensure_table(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT version_id, mapping_type, filename, sha256, created_at,
                   created_by, is_active
            FROM mapping_versions
            WHERE mapping_type = ?
            ORDER BY created_at DESC, version_id DESC
            """,
            (mapping_type,),
        ).fetchall()
    return [dict(row) for row in rows]


def rollback_mapping(
    db_path: str,
    mappings_dir: str,
    mapping_type: str,
    version_id: str,
    created_by: str,
) -> None:
    """
    Roll back to a previous version: mirror its CSV to the active path and
    mark it active (deactivating all others).
    """
    _ensure_table(db_path)
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT version_id FROM mapping_versions WHERE version_id = ? AND mapping_type = ?",
            (version_id, mapping_type),
        ).fetchone()
        if row is None:
            raise MappingStoreError(
                f"Version '{version_id}' not found for mapping type '{mapping_type}'"
            )

        # Mirror the versioned CSV to the active path
        versioned_path = os.path.join(
            _versioned_dir(mappings_dir, mapping_type), f"{version_id}.csv"
        )
        if not os.path.exists(versioned_path):
            raise MappingStoreError(
                f"Versioned CSV not found on disk: {versioned_path}"
            )
        with open(versioned_path, 'r', encoding='utf-8') as f:
            content = f.read()
        _write_file_atomic(_active_path(mappings_dir, mapping_type), content)

        now = datetime.now(timezone.utc).isoformat()
        conn.execute("UPDATE mapping_versions SET is_active = 0 WHERE mapping_type = ?", (mapping_type,))
        conn.execute(
            "UPDATE mapping_versions SET is_active = 1, created_at = ?, created_by = ? WHERE version_id = ?",
            (now, created_by, version_id),
        )
        conn.commit()
