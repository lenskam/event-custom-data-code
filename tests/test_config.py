"""
Unit tests for config module.
"""

import os
from unittest.mock import patch

import pytest


class TestReadConfig:
    """Tests for read_config function."""

    def test_read_config_defaults(self):
        """Test reading config with default values."""
        from core.config import read_config

        with patch.dict(os.environ, {}, clear=True):
            config = read_config()

        assert config["dhis2_base_url"] == "https://165.211.23.6:5000"
        assert config["attribute_code"] == "code_bunec"
        assert config["events_query_params"] == ""
        assert config["dhis2_user"] == ""
        assert config["dhis2_pass"] == ""
        assert config["mapping_csv_path"] == ""
        assert config["mapping_csv_delimiter"] == ","
        assert config["mapping_csv_uid_col"] == "orgUnit_uid"
        assert config["mapping_csv_code_col"] == "custom_code"
        assert config["cec_attribute_id"] == ""

    def test_read_config_from_env(self):
        """Test reading config from environment variables."""
        from core.config import read_config

        env_vars = {
            "DHIS2_BASE_URL": "https://custom.dhis2.org/api",
            "ATTRIBUTE_CODE": "custom_attr",
            "EVENTS_QUERY_PARAMS": "program=test&orgUnit=test",
            "DHIS2_USER": "customuser",
            "DHIS2_PASS": "custompass",
            "MAPPING_CSV_PATH": "/custom/path.csv",
            "MAPPING_CSV_DELIMITER": ";",
            "MAPPING_CSV_UID_COL": "uid",
            "MAPPING_CSV_CODE_COL": "code",
            "CEC_ATTRIBUTE_ID": "cec-attribute-uid",
        }

        with patch.dict(os.environ, env_vars, clear=True):
            config = read_config()

        assert config["dhis2_base_url"] == "https://custom.dhis2.org/api"  # no channel configured
        assert config["attribute_code"] == "custom_attr"
        assert config["events_query_params"] == "program=test&orgUnit=test"
        assert config["dhis2_user"] == "customuser"
        assert config["dhis2_pass"] == "custompass"
        assert config["mapping_csv_path"] == "/custom/path.csv"
        assert config["mapping_csv_delimiter"] == ";"
        assert config["mapping_csv_uid_col"] == "uid"
        assert config["mapping_csv_code_col"] == "code"
        assert config["cec_attribute_id"] == "cec-attribute-uid"

    def test_read_config_with_overrides(self):
        """Test reading config with overrides."""
        from core.config import read_config

        with patch.dict(os.environ, {"DHIS2_BASE_URL": "https://env.dhis2.org/api"}, clear=True):
            config = read_config(overrides={"dhis2_base_url": "https://override.dhis2.org/api"})

        assert config["dhis2_base_url"] == "https://override.dhis2.org/api"

    def test_read_config_overrides_env(self):
        """Test that overrides take precedence over environment variables."""
        from core.config import read_config

        env_vars = {
            "DHIS2_BASE_URL": "https://env.dhis2.org/api",
            "ATTRIBUTE_CODE": "env_attr",
        }

        with patch.dict(os.environ, env_vars, clear=True):
            config = read_config(overrides={
                "dhis2_base_url": "https://override.dhis2.org/api",
                "attribute_code": "override_attr",
            })

        assert config["dhis2_base_url"] == "https://override.dhis2.org/api"
        assert config["attribute_code"] == "override_attr"


class TestLoadDotEnv:
    """Tests for the dependency-free .env loader."""

    def test_strips_inline_comment(self, tmp_path):
        """Unquoted values have a trailing ' # comment' removed."""
        from core.config import load_dotenv

        env_file = tmp_path / ".env"
        env_file.write_text("MAPPING_CSV_PATH=mapping.csv  # or leave empty for DHIS2\n")

        with patch.dict(os.environ, {}, clear=True):
            loaded = load_dotenv(str(env_file))

            assert loaded["MAPPING_CSV_PATH"] == "mapping.csv"
            assert os.environ["MAPPING_CSV_PATH"] == "mapping.csv"

    def test_preserves_hash_inside_quoted_value(self, tmp_path):
        """Quoted values keep '#' characters verbatim."""
        from core.config import load_dotenv

        env_file = tmp_path / ".env"
        env_file.write_text('DHIS2_PASS="pa#ss word"\n')

        with patch.dict(os.environ, {}, clear=True):
            loaded = load_dotenv(str(env_file))

        assert loaded["DHIS2_PASS"] == "pa#ss word"

    def test_preserves_hash_without_preceding_space(self, tmp_path):
        """A '#' not preceded by whitespace is part of the value."""
        from core.config import load_dotenv

        env_file = tmp_path / ".env"
        env_file.write_text("DHIS2_PASS=pa#ss\n")

        with patch.dict(os.environ, {}, clear=True):
            loaded = load_dotenv(str(env_file))

        assert loaded["DHIS2_PASS"] == "pa#ss"

    def test_ignores_blank_and_comment_lines(self, tmp_path):
        """Blank lines and full-line comments are skipped."""
        from core.config import load_dotenv

        env_file = tmp_path / ".env"
        env_file.write_text("\n# a comment\n\nKEY=value\n")

        with patch.dict(os.environ, {}, clear=True):
            loaded = load_dotenv(str(env_file))

        assert loaded == {"KEY": "value"}

    def test_missing_file_returns_empty(self, tmp_path):
        """A missing .env file is not an error."""
        from core.config import load_dotenv

        with patch.dict(os.environ, {}, clear=True):
            loaded = load_dotenv(str(tmp_path / "nope.env"))

        assert loaded == {}


class TestValidateConfig:
    """Tests for validate_config function."""

    def test_validate_config_valid(self):
        """Test validation with valid config."""
        from core.config import validate_config

        config = {
            "dhis2_base_url": "https://test.dhis2.org/api",
            "attribute_code": "code_bunec",
            "events_query_params": "program=test&orgUnit=test",
            "dhis2_user": "testuser",
            "dhis2_pass": "testpass",
        }

        error = validate_config(config, require_dhis2_creds=True)

        assert error is None

    def test_validate_config_missing_credentials(self):
        """Test validation fails when credentials missing (now accepts PAT or Basic Auth)."""
        from core.config import validate_config

        config = {
            "dhis2_base_url": "https://test.dhis2.org/api",
            "attribute_code": "code_bunec",
            "events_query_params": "program=test&orgUnit=test",
            "dhis2_user": "",
            "dhis2_pass": "",
        }

        error = validate_config(config, require_dhis2_creds=True)

        assert error is not None
        # Now accepts either PAT or Basic Auth
        assert "DHIS2 credentials required" in error

    def test_validate_config_missing_query_params(self):
        """Test validation fails when query params missing."""
        from core.config import validate_config

        config = {
            "dhis2_base_url": "https://test.dhis2.org/api",
            "attribute_code": "code_bunec",
            "events_query_params": "",
            "dhis2_user": "testuser",
            "dhis2_pass": "testpass",
        }

        error = validate_config(config, require_dhis2_creds=True)

        assert error is not None
        assert "EVENTS_QUERY_PARAMS" in error

    def test_validate_config_no_dhis2_creds_required(self):
        """Test validation passes without creds when not required."""
        from core.config import validate_config

        config = {
            "dhis2_base_url": "https://test.dhis2.org/api",
            "attribute_code": "code_bunec",
            "events_query_params": "program=test&orgUnit=test",
            "dhis2_user": "",
            "dhis2_pass": "",
        }

        error = validate_config(config, require_dhis2_creds=False)

        assert error is None