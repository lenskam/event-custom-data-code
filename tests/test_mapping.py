"""
Unit tests for mapping module.
"""

import csv
import tempfile
from pathlib import Path
from unittest.mock import MagicMock

import pytest


class TestLoadCsvMapping:
    """Tests for load_csv_mapping function."""

    def test_load_csv_mapping_basic(self, sample_mapping_csv):
        """Test loading CSV mapping with default column names."""
        from core.mapping import load_csv_mapping

        config = {
            "mapping_csv_path": sample_mapping_csv,
            "mapping_csv_delimiter": ",",
            "mapping_csv_uid_col": "orgUnit_uid",
            "mapping_csv_code_col": "custom_code",
        }

        result = load_csv_mapping(config)

        assert len(result) == 4
        assert result["cfCqpzvsgXZ"] == "BUNEC001"
        assert result["O6uvpzGd5pu"] == "BUNEC002"
        assert result["fdc6uOvgoji"] == "BUNEC003"
        assert result["lc3eMKPLqoK"] == "BUNEC004"

    def test_load_csv_mapping_custom_delimiter(self):
        """Test loading CSV with custom delimiter."""
        from core.mapping import load_csv_mapping

        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            f.write("orgUnit_uid;custom_code\n")
            f.write("test1;CODE1\n")
            f.write("test2;CODE2\n")
            temp_path = f.name

        try:
            config = {
                "mapping_csv_path": temp_path,
                "mapping_csv_delimiter": ";",
                "mapping_csv_uid_col": "orgUnit_uid",
                "mapping_csv_code_col": "custom_code",
            }

            result = load_csv_mapping(config)

            assert len(result) == 2
            assert result["test1"] == "CODE1"
            assert result["test2"] == "CODE2"
        finally:
            Path(temp_path).unlink()

    def test_load_csv_mapping_custom_columns(self):
        """Test loading CSV with custom column names."""
        from core.mapping import load_csv_mapping

        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            f.write("uid,code\n")
            f.write("abc,XYZ1\n")
            f.write("def,XYZ2\n")
            temp_path = f.name

        try:
            config = {
                "mapping_csv_path": temp_path,
                "mapping_csv_delimiter": ",",
                "mapping_csv_uid_col": "uid",
                "mapping_csv_code_col": "code",
            }

            result = load_csv_mapping(config)

            assert len(result) == 2
            assert result["abc"] == "XYZ1"
            assert result["def"] == "XYZ2"
        finally:
            Path(temp_path).unlink()

    def test_load_csv_mapping_empty_path(self):
        """Test loading CSV with empty path returns empty dict."""
        from core.mapping import load_csv_mapping

        config = {
            "mapping_csv_path": "",
            "mapping_csv_delimiter": ",",
            "mapping_csv_uid_col": "orgUnit_uid",
            "mapping_csv_code_col": "custom_code",
        }

        result = load_csv_mapping(config)

        assert result == {}

    def test_load_csv_mapping_nonexistent_file(self):
        """Test loading CSV with nonexistent file returns empty dict."""
        from core.mapping import load_csv_mapping

        config = {
            "mapping_csv_path": "/nonexistent/path.csv",
            "mapping_csv_delimiter": ",",
            "mapping_csv_uid_col": "orgUnit_uid",
            "mapping_csv_code_col": "custom_code",
        }

        result = load_csv_mapping(config)

        assert result == {}

    def test_load_csv_mapping_skips_empty_rows(self):
        """Test that empty rows in CSV are skipped."""
        from core.mapping import load_csv_mapping

        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            f.write("orgUnit_uid,custom_code\n")
            f.write("test1,CODE1\n")
            f.write("\n")  # empty row
            f.write(", \n")  # row with only whitespace
            f.write("test2,CODE2\n")
            temp_path = f.name

        try:
            config = {
                "mapping_csv_path": temp_path,
                "mapping_csv_delimiter": ",",
                "mapping_csv_uid_col": "orgUnit_uid",
                "mapping_csv_code_col": "custom_code",
            }

            result = load_csv_mapping(config)

            assert len(result) == 2
        finally:
            Path(temp_path).unlink()


class TestFetchOrgunitAttributeMap:
    """Tests for fetch_orgunit_attribute_map function."""

    def test_fetch_orgunit_attribute_map(self, mock_dhis2_client):
        """Test fetching org unit attribute map from DHIS2."""
        from core.mapping import fetch_orgunit_attribute_map

        result = fetch_orgunit_attribute_map(mock_dhis2_client, "code_bunec")

        assert len(result) == 4
        assert result["cfCqpzvsgXZ"] == "BUNEC001"
        assert result["O6uvpzGd5pu"] == "BUNEC002"
        assert result["fdc6uOvgoji"] == "BUNEC003"
        assert result["lc3eMKPLqoK"] == "BUNEC004"

        # Verify the client was called correctly
        mock_dhis2_client.get.assert_called_once()
        call_args = mock_dhis2_client.get.call_args
        assert "orgUnits" in call_args[0][0]
        assert call_args[1]["params"]["filter"] == "attributeValues.attribute.code:eq:code_bunec"

    def test_fetch_orgunit_attribute_map_with_attribute_id(self, fresh_mock_dhis2_client):
        """Test fetching with attribute ID instead of code."""
        from core.mapping import fetch_orgunit_attribute_map

        # Modify mock to return attribute by ID
        fresh_mock_dhis2_client.get.return_value = {
            "organisationUnits": [
                {
                    "id": "test1",
                    "attributeValues": [
                        {"attribute": {"id": "attr123", "code": "other"}, "value": "VALUE1"}
                    ]
                }
            ]
        }

        result = fetch_orgunit_attribute_map(fresh_mock_dhis2_client, "attr123")

        assert result["test1"] == "VALUE1"

    def test_fetch_orgunit_attribute_map_empty_response(self, fresh_mock_dhis2_client):
        """Test fetching when DHIS2 returns no org units."""
        from core.mapping import fetch_orgunit_attribute_map

        fresh_mock_dhis2_client.get.return_value = {"organisationUnits": []}

        result = fetch_orgunit_attribute_map(fresh_mock_dhis2_client, "code_bunec")

        assert result == {}

    def test_fetch_orgunit_attribute_map_missing_attribute(self, fresh_mock_dhis2_client):
        """Test fetching when org units don't have the target attribute."""
        from core.mapping import fetch_orgunit_attribute_map

        fresh_mock_dhis2_client.get.return_value = {
            "organisationUnits": [
                {"id": "test1", "attributeValues": [{"attribute": {"code": "other"}, "value": "VALUE"}]}
            ]
        }

        result = fetch_orgunit_attribute_map(fresh_mock_dhis2_client, "code_bunec")

        assert result == {}