"""
Audit log write/read helper backed by SQLite.

Records administrative actions (mapping uploads, config reloads, settings
changes) so there is an immutable trail of who changed what and when.
"""

import sqlite3
import json
from typing import Any, Dict, List, Optional


def _connect(db_path: str) -> sqlite3.Connection:
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    return conn


def write_audit(
    db_path: str,
    action: str,
    actor: str,
    target: str,
    details: Optional[Dict[str, Any]] = None,
    correlation_id: str = '',
) -> int:
    """
    Write an audit log entry.

    Returns the new row id.
    """
    details_json = json.dumps(details, ensure_ascii=False) if details is not None else None

    with _connect(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO audit_log (action, actor, target, details, correlation_id)
            VALUES (?, ?, ?, ?, ?)
            """,
            (action, actor, target, details_json, correlation_id),
        )
        conn.commit()
        return int(cursor.lastrowid)


def get_audit_log(
    db_path: str,
    limit: int = 100,
    offset: int = 0,
) -> List[Dict[str, Any]]:
    """
    Return audit log entries in reverse chronological order.
    """
    with _connect(db_path) as conn:
        cursor = conn.execute(
            """
            SELECT id, action, actor, target, details, created_at, correlation_id
            FROM audit_log
            ORDER BY created_at DESC, id DESC
            LIMIT ? OFFSET ?
            """,
            (limit, offset),
        )
        return [_row_to_dict(row) for row in cursor.fetchall()]


def get_audit_log_by_action(
    db_path: str,
    action: str,
    limit: int = 100,
) -> List[Dict[str, Any]]:
    """
    Return audit log entries filtered by action, reverse chronological.
    """
    with _connect(db_path) as conn:
        cursor = conn.execute(
            """
            SELECT id, action, actor, target, details, created_at, correlation_id
            FROM audit_log
            WHERE action = ?
            ORDER BY created_at DESC, id DESC
            LIMIT ?
            """,
            (action, limit),
        )
        return [_row_to_dict(row) for row in cursor.fetchall()]


def _row_to_dict(row: sqlite3.Row) -> Dict[str, Any]:
    entry = dict(row)
    if entry.get('details'):
        try:
            entry['details'] = json.loads(entry['details'])
        except (json.JSONDecodeError, TypeError):
            pass
    return entry
