"""
Runtime settings store backed by SQLite.

Holds overridable runtime parameters (separate from secrets/URLs in .env).
Only keys in ALLOWED_SETTING_KEYS may be stored, keeping a tight boundary
around what the admin endpoint can change.
"""

import sqlite3
from typing import Any, Dict, List, Optional

# Explicit allowlist of runtime keys the admin endpoint may override.
# Credentials, URLs, and mapping paths stay in .env / server-controlled.
ALLOWED_SETTING_KEYS = frozenset({
    'events_query_params',
    'event_query_default',
    'page_size',
    'sync_duplicate_mode',
    'transform_cec',
    'transform_dataelements',
    'transform_options',
    'validate_input',
    'validate_output',
    'validation_strict',
})


def _connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def is_allowed_key(key: str) -> bool:
    """Return True when key is in the allowlist (case-insensitive)."""
    return key.strip().lower() in ALLOWED_SETTING_KEYS


def _ensure_table(db_path: str) -> None:
    with _connect(db_path) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_by TEXT
            )
        """)
        conn.commit()


def set_setting(
    db_path: str,
    key: str,
    value: str,
    updated_by: str,
) -> None:
    """
    Set (insert or update) a runtime setting.

    Raises ValueError when key is not in the allowlist.
    """
    normalized_key = key.strip().lower()
    if not is_allowed_key(normalized_key):
        raise ValueError(f"Setting key '{key}' is not allowed")

    _ensure_table(db_path)
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO settings (key, value, updated_by)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET
                value = excluded.value,
                updated_by = excluded.updated_by,
                updated_at = CURRENT_TIMESTAMP
            """,
            (normalized_key, value, updated_by),
        )
        conn.commit()


def get_setting(db_path: str, key: str) -> Optional[str]:
    """Return the value for a setting, or None when not present."""
    _ensure_table(db_path)
    normalized_key = key.strip().lower()
    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT value FROM settings WHERE key = ?",
            (normalized_key,),
        ).fetchone()
    return row[0] if row is not None else None


def list_settings(db_path: str) -> List[Dict[str, Any]]:
    """Return all settings as a list of dicts."""
    _ensure_table(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT key, value, updated_at, updated_by
            FROM settings
            ORDER BY key
            """
        ).fetchall()
    return [dict(row) for row in rows]


def delete_setting(db_path: str, key: str) -> None:
    """Delete a setting. No-op when the key does not exist."""
    _ensure_table(db_path)
    normalized_key = key.strip().lower()
    with _connect(db_path) as conn:
        conn.execute(
            "DELETE FROM settings WHERE key = ?",
            (normalized_key,),
        )
        conn.commit()
