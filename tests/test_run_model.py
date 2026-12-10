"""
Tests for core.run_model - run creation, status, and structured results.

The run model gives OpenFn a pollable run id (202 Accepted) and a structured
result (fetched, transformed, sent, skipped, errors, mapping version, duration).
"""

import json
import sqlite3
import tempfile
import uuid
from pathlib import Path
from unittest.mock import patch

import pytest

from core.run_model import (
    complete_run,
    create_run,
    get_run,
    update_run,
)
from core.version import get_version_info

RUN_TABLE_SQL = """
    CREATE TABLE IF NOT EXISTS runs (
        id TEXT PRIMARY KEY,
        status TEXT NOT NULL,
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        completed_at TIMESTAMP,
        fetched_count INTEGER DEFAULT 0,
        transformed_count INTEGER DEFAULT 0,
        sent_count INTEGER DEFAULT 0,
        skipped_count INTEGER DEFAULT 0,
        error_count INTEGER DEFAULT 0,
        mapping_version TEXT,
        duration_ms INTEGER,
        result_payload TEXT,
        correlation_id TEXT
    )
"""


@pytest.fixture
def tmp_db_path():
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        path = f.name
    yield path
    Path(path).unlink(missing_ok=True)


@pytest.fixture
def db_conn(tmp_db_path):
    conn = sqlite3.connect(tmp_db_path)
    conn.execute(RUN_TABLE_SQL)
    conn.commit()
    yield conn
    conn.close()


class TestCreateRun:
    def test_creates_run_with_pending_status(self, db_conn):
        run_id = create_run(db_conn, correlation_id="corr-123")

        assert isinstance(run_id, str)
        uuid.UUID(run_id)  # valid UUID

        row = db_conn.execute(
            "SELECT status, correlation_id FROM runs WHERE id = ?", (run_id,)
        ).fetchone()
        assert row[0] == "pending"
        assert row[1] == "corr-123"

    def test_creates_run_without_correlation_id(self, db_conn):
        run_id = create_run(db_conn)

        row = db_conn.execute(
            "SELECT correlation_id FROM runs WHERE id = ?", (run_id,)
        ).fetchone()
        assert row[0] is None

    def test_creates_run_with_mapping_version(self, db_conn):
        mapping_version = "abc123def456"
        run_id = create_run(db_conn, mapping_version=mapping_version)

        row = db_conn.execute(
            "SELECT mapping_version FROM runs WHERE id = ?", (run_id,)
        ).fetchone()
        assert row[0] == mapping_version


class TestGetRun:
    def test_returns_none_for_missing_run(self, db_conn):
        assert get_run(db_conn, "nonexistent-id") is None

    def test_returns_run_as_dict(self, db_conn):
        run_id = create_run(db_conn, correlation_id="corr-123")

        result = get_run(db_conn, run_id)

        assert result is not None
        assert result["id"] == run_id
        assert result["status"] == "pending"
        assert result["correlation_id"] == "corr-123"
        assert result["fetched_count"] == 0
        assert result["transformed_count"] == 0
        assert result["sent_count"] == 0
        assert result["skipped_count"] == 0
        assert result["error_count"] == 0
        assert result["created_at"] is not None


class TestUpdateRun:
    def test_updates_run_fields(self, db_conn):
        run_id = create_run(db_conn)

        update_run(
            db_conn,
            run_id,
            status="completed",
            fetched_count=100,
            transformed_count=95,
            sent_count=90,
            skipped_count=5,
            error_count=0,
            duration_ms=1500,
        )

        result = get_run(db_conn, run_id)
        assert result["status"] == "completed"
        assert result["fetched_count"] == 100
        assert result["transformed_count"] == 95
        assert result["sent_count"] == 90
        assert result["skipped_count"] == 5
        assert result["error_count"] == 0
        assert result["duration_ms"] == 1500
        assert result["completed_at"] is not None


class TestCompleteRun:
    def test_completes_run_with_structured_result(self, db_conn):
        run_id = create_run(db_conn)

        result_payload = {
            "fetched": 100,
            "transformed": 95,
            "sent": 90,
            "skipped": 5,
            "errors": [],
            "mapping_version": "abc123",
            "duration_ms": 1500,
        }

        completed = complete_run(
            db_conn,
            run_id,
            result_payload=result_payload,
            duration_ms=1500,
        )

        assert completed["status"] == "completed"
        assert completed["fetched_count"] == 100
        assert completed["transformed_count"] == 95
        assert completed["sent_count"] == 90
        assert completed["skipped_count"] == 5
        assert completed["error_count"] == 0
        assert completed["duration_ms"] == 1500
        assert completed["completed_at"] is not None

        stored = json.loads(completed["result_payload"])
        assert stored["fetched"] == 100
        assert stored["mapping_version"] == "abc123"


class TestRunModelIntegration:
    def test_full_run_lifecycle(self, db_conn):
        # Create
        run_id = create_run(db_conn, correlation_id="corr-xyz")
        assert get_run(db_conn, run_id)["status"] == "pending"

        # Update mid-run
        update_run(db_conn, run_id, fetched_count=50, transformed_count=48)
        assert get_run(db_conn, run_id)["fetched_count"] == 50

        # Complete
        completed = complete_run(
            db_conn,
            run_id,
            result_payload={"fetched": 50, "transformed": 48, "sent": 45, "skipped": 3, "errors": []},
            duration_ms=2000,
        )
        assert completed["status"] == "completed"
        assert get_run(db_conn, run_id)["status"] == "completed"
