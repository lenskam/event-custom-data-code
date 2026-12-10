"""
Tests for core.audit - audit log write/read helper backed by SQLite.
"""

import json
import sqlite3
import os

import pytest

from core.audit import write_audit, get_audit_log, get_audit_log_by_action


@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "audit.db")
    # Ensure the audit_log table exists
    with sqlite3.connect(path) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                action TEXT NOT NULL,
                actor TEXT NOT NULL,
                target TEXT NOT NULL,
                details TEXT,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                correlation_id TEXT
            )
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_audit_action ON audit_log(action)
        """)
        conn.execute("""
            CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_log(created_at)
        """)
        conn.commit()
    yield path


class TestWriteAudit:
    def test_write_audit_inserts_row_and_returns_id(self, db_path):
        audit_id = write_audit(
            db_path,
            action='mapping_upload',
            actor='admin',
            target='orgunit_mapping.csv',
            details={'sha256': 'abc123', 'rows': 42},
            correlation_id='corr-123',
        )

        assert isinstance(audit_id, int)
        assert audit_id > 0

    def test_write_audit_stores_all_fields(self, db_path):
        audit_id = write_audit(
            db_path,
            action='mapping_upload',
            actor='admin',
            target='orgunit_mapping.csv',
            details={'sha256': 'abc123'},
            correlation_id='corr-123',
        )

        with sqlite3.connect(db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT * FROM audit_log WHERE id = ?", (audit_id,)
            ).fetchone()

        assert row is not None
        assert row['action'] == 'mapping_upload'
        assert row['actor'] == 'admin'
        assert row['target'] == 'orgunit_mapping.csv'
        assert row['correlation_id'] == 'corr-123'
        assert json.loads(row['details']) == {'sha256': 'abc123'}
        assert row['created_at'] is not None

    def test_write_audit_defaults_details_to_null(self, db_path):
        audit_id = write_audit(
            db_path,
            action='reload',
            actor='system',
            target='config',
        )

        with sqlite3.connect(db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT details FROM audit_log WHERE id = ?", (audit_id,)
            ).fetchone()

        assert row['details'] is None

    def test_write_audit_defaults_correlation_id_to_empty(self, db_path):
        audit_id = write_audit(
            db_path,
            action='reload',
            actor='system',
            target='config',
        )

        with sqlite3.connect(db_path) as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT correlation_id FROM audit_log WHERE id = ?", (audit_id,)
            ).fetchone()

        assert row['correlation_id'] == ''


class TestGetAuditLog:
    def test_get_audit_log_returns_entries_reverse_chronological(self, db_path):
        write_audit(db_path, 'action_a', 'actor_a', 'target_a')
        write_audit(db_path, 'action_b', 'actor_b', 'target_b')
        write_audit(db_path, 'action_c', 'actor_c', 'target_c')

        entries = get_audit_log(db_path)

        assert len(entries) == 3
        assert entries[0]['action'] == 'action_c'
        assert entries[1]['action'] == 'action_b'
        assert entries[2]['action'] == 'action_a'

    def test_get_audit_log_respects_limit(self, db_path):
        for i in range(5):
            write_audit(db_path, f'action_{i}', 'actor', f'target_{i}')

        entries = get_audit_log(db_path, limit=2)

        assert len(entries) == 2
        assert entries[0]['action'] == 'action_4'
        assert entries[1]['action'] == 'action_3'

    def test_get_audit_log_respects_offset(self, db_path):
        for i in range(5):
            write_audit(db_path, f'action_{i}', 'actor', f'target_{i}')

        entries = get_audit_log(db_path, limit=2, offset=2)

        assert len(entries) == 2
        assert entries[0]['action'] == 'action_2'
        assert entries[1]['action'] == 'action_1'

    def test_get_audit_log_empty_db(self, db_path):
        entries = get_audit_log(db_path)
        assert entries == []


class TestGetAuditLogByAction:
    def test_get_audit_log_by_action_filters(self, db_path):
        write_audit(db_path, 'mapping_upload', 'actor_a', 'target_a')
        write_audit(db_path, 'reload', 'actor_b', 'target_b')
        write_audit(db_path, 'mapping_upload', 'actor_c', 'target_c')

        entries = get_audit_log_by_action(db_path, 'mapping_upload')

        assert len(entries) == 2
        assert all(e['action'] == 'mapping_upload' for e in entries)

    def test_get_audit_log_by_action_no_match(self, db_path):
        write_audit(db_path, 'mapping_upload', 'actor_a', 'target_a')

        entries = get_audit_log_by_action(db_path, 'nonexistent')
        assert entries == []
