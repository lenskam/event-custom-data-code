"""
Run model for long-running mediator exports.

Provides run creation (202 Accepted + run id), run status lookup
(GET /runs/{id}), and structured result assembly. Backed by the `runs`
table in the SQLite sync log database.
"""

import json
import sqlite3
import uuid
from datetime import datetime, timezone
from typing import Any, Dict, Optional

from core.version import get_version_info


def create_run(
    conn: sqlite3.Connection,
    correlation_id: Optional[str] = None,
    mapping_version: Optional[str] = None,
) -> str:
    """Create a new run record with 'pending' status. Returns the run id."""
    run_id = str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO runs (id, status, correlation_id, mapping_version)
        VALUES (?, 'pending', ?, ?)
        """,
        (run_id, correlation_id, mapping_version),
    )
    conn.commit()
    return run_id


def get_run(conn: sqlite3.Connection, run_id: str) -> Optional[Dict[str, Any]]:
    """Return a run record as a dict, or None if not found."""
    conn.row_factory = sqlite3.Row
    row = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
    if row is None:
        return None
    return dict(row)


def update_run(
    conn: sqlite3.Connection,
    run_id: str,
    status: Optional[str] = None,
    fetched_count: Optional[int] = None,
    transformed_count: Optional[int] = None,
    sent_count: Optional[int] = None,
    skipped_count: Optional[int] = None,
    error_count: Optional[int] = None,
    duration_ms: Optional[int] = None,
    mapping_version: Optional[str] = None,
    result_payload: Optional[str] = None,
) -> None:
    """Update fields on a run record. Sets completed_at when status becomes terminal."""
    updates: list[str] = []
    params: list[Any] = []

    if status is not None:
        updates.append("status = ?")
        params.append(status)
        if status in ("completed", "failed"):
            updates.append("completed_at = ?")
            params.append(datetime.now(timezone.utc).isoformat())

    if result_payload is not None:
        updates.append("result_payload = ?")
        params.append(result_payload)

    for field, value in (
        ("fetched_count", fetched_count),
        ("transformed_count", transformed_count),
        ("sent_count", sent_count),
        ("skipped_count", skipped_count),
        ("error_count", error_count),
        ("duration_ms", duration_ms),
        ("mapping_version", mapping_version),
    ):
        if value is not None:
            updates.append(f"{field} = ?")
            params.append(value)

    if not updates:
        return

    params.append(run_id)
    conn.execute(
        f"UPDATE runs SET {', '.join(updates)} WHERE id = ?",
        params,
    )
    conn.commit()


def complete_run(
    conn: sqlite3.Connection,
    run_id: str,
    result_payload: Dict[str, Any],
    duration_ms: Optional[int] = None,
) -> Dict[str, Any]:
    """Mark a run as completed with its structured result payload. Returns the updated run dict."""
    update_run(
        conn,
        run_id,
        status="completed",
        result_payload=json.dumps(result_payload, ensure_ascii=False),
        duration_ms=duration_ms,
        fetched_count=result_payload.get("fetched", 0),
        transformed_count=result_payload.get("transformed", 0),
        sent_count=result_payload.get("sent", 0),
        skipped_count=result_payload.get("skipped", 0),
        error_count=len(result_payload.get("errors", [])),
    )
    return get_run(conn, run_id)
