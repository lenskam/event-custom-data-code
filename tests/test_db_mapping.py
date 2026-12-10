"""
Unit tests for database mapping module (TDD - written first).
"""

import pytest
import tempfile
import os
from pathlib import Path


class TestDBMappingConfig:
    """Tests for DBMappingConfig."""

    def test_config_creation(self):
        """Test creating a DB mapping configuration."""
        from core.db_mapping import DBMappingConfig

        config = DBMappingConfig(
            db_url="sqlite:///test.db",
            query="SELECT uid, code FROM mapping",
            uid_column="uid",
            code_column="code"
        )

        assert config.db_url == "sqlite:///test.db"
        assert config.query == "SELECT uid, code FROM mapping"
        assert config.uid_column == "uid"
        assert config.code_column == "code"

    def test_config_defaults(self):
        """Test config with default column names."""
        from core.db_mapping import DBMappingConfig

        config = DBMappingConfig(
            db_url="sqlite:///test.db",
            query="SELECT orgunit_uid, custom_code FROM mapping"
        )

        assert config.uid_column == "uid"
        assert config.code_column == "code"


class TestDBMappingResolver:
    """Tests for DBMappingResolver."""

    def test_sqlite_connection_and_query(self):
        """Test SQLite connection and query execution."""
        from core.db_mapping import DBMappingResolver, DBMappingConfig

        # Create a temporary SQLite database
        with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
            db_path = f.name

        try:
            import sqlite3
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE orgunit_mapping (
                    uid TEXT PRIMARY KEY,
                    code TEXT NOT NULL
                )
            """)
            cursor.executemany(
                "INSERT INTO orgunit_mapping (uid, code) VALUES (?, ?)",
                [
                    ("ou1", "CODE1"),
                    ("ou2", "CODE2"),
                    ("ou3", "CODE3"),
                ]
            )
            conn.commit()
            conn.close()

            config = DBMappingConfig(
                db_url=f"sqlite:///{db_path}",
                query="SELECT uid, code FROM orgunit_mapping",
                uid_column="uid",
                code_column="code"
            )

            resolver = DBMappingResolver(config)
            result = resolver.resolve()

            assert len(result) == 3
            assert result["ou1"] == "CODE1"
            assert result["ou2"] == "CODE2"
            assert result["ou3"] == "CODE3"

        finally:
            os.unlink(db_path)

    def test_postgresql_connection_string(self):
        """Test PostgreSQL connection string format."""
        from core.db_mapping import DBMappingConfig

        config = DBMappingConfig(
            db_url="postgresql://user:pass@localhost:5432/dhis2",
            query="SELECT uid, code FROM mapping",
            uid_column="uid",
            code_column="code"
        )

        assert config.db_url == "postgresql://user:pass@localhost:5432/dhis2"

    def test_empty_result(self):
        """Test empty query result returns empty dict."""
        from core.db_mapping import DBMappingResolver, DBMappingConfig

        with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
            db_path = f.name

        try:
            import sqlite3
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE orgunit_mapping (
                    uid TEXT PRIMARY KEY,
                    code TEXT NOT NULL
                )
            """)
            conn.commit()
            conn.close()

            config = DBMappingConfig(
                db_url=f"sqlite:///{db_path}",
                query="SELECT uid, code FROM orgunit_mapping",
                uid_column="uid",
                code_column="code"
            )

            resolver = DBMappingResolver(config)
            result = resolver.resolve()

            assert result == {}

        finally:
            os.unlink(db_path)

    def test_duplicate_uid_keeps_last(self):
        """Test duplicate UIDs in query result (last wins)."""
        from core.db_mapping import DBMappingResolver, DBMappingConfig

        with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
            db_path = f.name

        try:
            import sqlite3
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE orgunit_mapping (
                    uid TEXT,
                    code TEXT
                )
            """)
            cursor.executemany(
                "INSERT INTO orgunit_mapping (uid, code) VALUES (?, ?)",
                [
                    ("ou1", "CODE1"),
                    ("ou1", "CODE1_UPDATED"),  # duplicate
                    ("ou2", "CODE2"),
                ]
            )
            conn.commit()
            conn.close()

            config = DBMappingConfig(
                db_url=f"sqlite:///{db_path}",
                query="SELECT uid, code FROM orgunit_mapping",
                uid_column="uid",
                code_column="code"
            )

            resolver = DBMappingResolver(config)
            result = resolver.resolve()

            # Last value should win
            assert result["ou1"] == "CODE1_UPDATED"
            assert result["ou2"] == "CODE2"

        finally:
            os.unlink(db_path)

    def test_connection_error_handling(self):
        """Test handling of connection errors."""
        from core.db_mapping import DBMappingResolver, DBMappingConfig, DBMappingError

        config = DBMappingConfig(
            db_url="sqlite:///nonexistent/path/does/not/exist.db",
            query="SELECT uid, code FROM mapping",
            uid_column="uid",
            code_column="code"
        )

        resolver = DBMappingResolver(config)

        with pytest.raises(DBMappingError) as exc:
            resolver.resolve()

        assert "connection" in str(exc.value).lower() or "unable" in str(exc.value).lower()

    def test_invalid_query_error(self):
        """Test handling of invalid SQL query."""
        from core.db_mapping import DBMappingResolver, DBMappingConfig, DBMappingError

        with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
            db_path = f.name

        try:
            import sqlite3
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute("CREATE TABLE test (id INTEGER)")
            conn.commit()
            conn.close()

            config = DBMappingConfig(
                db_url=f"sqlite:///{db_path}",
                query="SELECT uid, code FROM nonexistent_table",
                uid_column="uid",
                code_column="code"
            )

            resolver = DBMappingResolver(config)

            with pytest.raises(DBMappingError) as exc:
                resolver.resolve()

            assert "query" in str(exc.value).lower() or "no such table" in str(exc.value).lower()

        finally:
            os.unlink(db_path)


class TestResolveDBMapping:
    """Tests for resolve_db_mapping function."""

    def test_resolve_db_mapping_orgunit(self):
        """Test resolve_db_mapping for orgunit type."""
        from core.db_mapping import resolve_db_mapping

        with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
            db_path = f.name

        try:
            import sqlite3
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE orgunit_mapping (
                    uid TEXT PRIMARY KEY,
                    code TEXT NOT NULL
                )
            """)
            cursor.executemany(
                "INSERT INTO orgunit_mapping (uid, code) VALUES (?, ?)",
                [("ou1", "CODE1"), ("ou2", "CODE2")]
            )
            conn.commit()
            conn.close()

            config = {
                'mapping_db_url': f"sqlite:///{db_path}",
                'mapping_db_query_orgunit': "SELECT uid, code FROM orgunit_mapping",
                'mapping_db_uid_col': "uid",
                'mapping_db_code_col': "code",
            }

            result, source = resolve_db_mapping(config, 'orgunit')

            assert result == {"ou1": "CODE1", "ou2": "CODE2"}
            assert source == 'db'

        finally:
            os.unlink(db_path)

    def test_resolve_db_mapping_dataelement(self):
        """Test resolve_db_mapping for dataelement type."""
        from core.db_mapping import resolve_db_mapping

        with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
            db_path = f.name

        try:
            import sqlite3
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE de_mapping (
                    dhis2_id TEXT PRIMARY KEY,
                    sigec_id TEXT NOT NULL
                )
            """)
            cursor.executemany(
                "INSERT INTO de_mapping (dhis2_id, sigec_id) VALUES (?, ?)",
                [("de1", "SIGEC_DE_001"), ("de2", "SIGEC_DE_002")]
            )
            conn.commit()
            conn.close()

            config = {
                'mapping_db_url': f"sqlite:///{db_path}",
                'mapping_db_query_dataelement': "SELECT dhis2_id, sigec_id FROM de_mapping",
                'mapping_db_uid_col': "dhis2_id",
                'mapping_db_code_col': "sigec_id",
            }

            result, source = resolve_db_mapping(config, 'dataelement')

            assert result == {"de1": "SIGEC_DE_001", "de2": "SIGEC_DE_002"}
            assert source == 'db'

        finally:
            os.unlink(db_path)

    def test_resolve_db_mapping_option(self):
        """Test resolve_db_mapping for option type."""
        from core.db_mapping import resolve_db_mapping

        with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
            db_path = f.name

        try:
            import sqlite3
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE option_mapping (
                    dhis2_option_code TEXT PRIMARY KEY,
                    sigec_option_code TEXT NOT NULL
                )
            """)
            cursor.executemany(
                "INSERT INTO option_mapping (dhis2_option_code, sigec_option_code) VALUES (?, ?)",
                [("OPT1", "SIGEC_OPT_1"), ("OPT2", "SIGEC_OPT_2")]
            )
            conn.commit()
            conn.close()

            config = {
                'mapping_db_url': f"sqlite:///{db_path}",
                'mapping_db_query_option': "SELECT dhis2_option_code, sigec_option_code FROM option_mapping",
                'mapping_db_uid_col': "dhis2_option_code",
                'mapping_db_code_col': "sigec_option_code",
            }

            result, source = resolve_db_mapping(config, 'option')

            assert result == {"OPT1": "SIGEC_OPT_1", "OPT2": "SIGEC_OPT_2"}
            assert source == 'db'

        finally:
            os.unlink(db_path)

    def test_resolve_db_mapping_no_config_returns_empty(self):
        """Test resolve_db_mapping with no DB config returns empty."""
        from core.db_mapping import resolve_db_mapping

        config = {}
        result, source = resolve_db_mapping(config, 'orgunit')

        assert result == {}
        assert source == 'none'

    def test_resolve_db_mapping_empty_url_returns_empty(self):
        """Test resolve_db_mapping with empty DB URL returns empty."""
        from core.db_mapping import resolve_db_mapping

        config = {'mapping_db_url': ''}
        result, source = resolve_db_mapping(config, 'orgunit')

        assert result == {}
        assert source == 'none'


class TestMappingPriority:
    """Tests for mapping priority: CSV > DB > DHIS2."""

    def test_csv_priority_over_db(self):
        """Test CSV mapping takes priority over DB."""
        from core.mapping import resolve_attribute_map
        from core.dhis2_client import DHIS2Client
        from unittest.mock import MagicMock

        # This test will be updated after integration
        pass


class TestDBMappingIntegration:
    """Integration tests for DB mapping in mediator."""

    def test_db_mapping_used_when_csv_not_configured(self):
        """Test DB mapping is used when CSV is not configured."""
        from core.db_mapping import resolve_db_mapping

        with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
            db_path = f.name

        try:
            import sqlite3
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE mapping (uid TEXT PRIMARY KEY, code TEXT)
            """)
            cursor.execute("INSERT INTO mapping (uid, code) VALUES ('ou1', 'DB_CODE1')")
            conn.commit()
            conn.close()

            config = {
                'mapping_csv_path': '',  # No CSV
                'mapping_db_url': f"sqlite:///{db_path}",
                'mapping_db_query_orgunit': "SELECT uid, code FROM mapping",
            }

            result, source = resolve_db_mapping(config, 'orgunit')

            assert result == {"ou1": "DB_CODE1"}
            assert source == 'db'

        finally:
            os.unlink(db_path)