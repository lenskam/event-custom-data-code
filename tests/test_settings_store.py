"""
Tests for core.settings_store - runtime settings CRUD backed by SQLite.
"""

import sqlite3

import pytest

from core.settings_store import (
    get_setting,
    set_setting,
    list_settings,
    delete_setting,
    is_allowed_key,
    ALLOWED_SETTING_KEYS,
)


@pytest.fixture
def db_path(tmp_path):
    path = str(tmp_path / "settings.db")
    with sqlite3.connect(path) as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_by TEXT
            )
        """)
        conn.commit()
    yield path


class TestAllowedKeys:
    def test_allowlist_contains_expected_keys(self):
        assert 'events_query_params' in ALLOWED_SETTING_KEYS
        assert 'page_size' in ALLOWED_SETTING_KEYS
        assert 'sync_duplicate_mode' in ALLOWED_SETTING_KEYS

    def test_is_allowed_key_true_for_allowlisted(self):
        assert is_allowed_key('events_query_params') is True
        assert is_allowed_key('PAGE_SIZE') is True  # case-insensitive

    def test_is_allowed_key_false_for_disallowed(self):
        assert is_allowed_key('dhis2_pass') is False
        assert is_allowed_key('target_system_url') is False
        assert is_allowed_key('') is False


class TestSetGetSetting:
    def test_set_and_get_setting(self, db_path):
        set_setting(db_path, 'events_query_params', 'orgUnit=abc', 'admin')

        value = get_setting(db_path, 'events_query_params')
        assert value == 'orgUnit=abc'

    def test_get_missing_setting_returns_none(self, db_path):
        assert get_setting(db_path, 'nonexistent_key') is None

    def test_set_setting_rejects_disallowed_key(self, db_path):
        with pytest.raises(ValueError, match='not allowed'):
            set_setting(db_path, 'dhis2_pass', 'secret', 'admin')

    def test_set_setting_updates_existing(self, db_path):
        set_setting(db_path, 'page_size', '100', 'admin')
        set_setting(db_path, 'page_size', '250', 'admin')

        assert get_setting(db_path, 'page_size') == '250'


class TestListSettings:
    def test_list_settings_returns_all(self, db_path):
        set_setting(db_path, 'page_size', '100', 'admin')
        set_setting(db_path, 'events_query_params', 'orgUnit=abc', 'admin')

        settings = list_settings(db_path)
        assert len(settings) == 2
        keys = {s['key'] for s in settings}
        assert keys == {'page_size', 'events_query_params'}

    def test_list_settings_empty(self, db_path):
        assert list_settings(db_path) == []


class TestDeleteSetting:
    def test_delete_setting_removes_it(self, db_path):
        set_setting(db_path, 'page_size', '100', 'admin')
        delete_setting(db_path, 'page_size')

        assert get_setting(db_path, 'page_size') is None

    def test_delete_missing_setting_is_noop(self, db_path):
        # Should not raise
        delete_setting(db_path, 'nonexistent_key')
