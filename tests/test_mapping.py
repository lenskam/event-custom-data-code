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

    def test_load_csv_mapping_case_insensitive_column_names(self):
        """Header column names match case-insensitively.

        The shipped mappings/orgunit_mapping.csv uses 'orgunit_uid' (lowercase)
        while the default config expects 'orgUnit_uid' - the columns must still
        match.
        """
        from core.mapping import load_csv_mapping

        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            f.write("orgunit_uid,custom_code\n")
            f.write("TXOrkshA5jJ,LTYASO001\n")
            f.write("hzc0KeiErBl,LTDEAN001\n")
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
            assert result["TXOrkshA5jJ"] == "LTYASO001"
            assert result["hzc0KeiErBl"] == "LTDEAN001"
        finally:
            Path(temp_path).unlink()

    def test_load_csv_mapping_ignores_bom(self):
        """A UTF-8 BOM on the header line does not break column matching."""
        from core.mapping import load_csv_mapping

        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False,
                                         encoding="utf-8-sig") as f:
            f.write("orgunit_uid,custom_code\n")
            f.write("abc,CODE1\n")
            temp_path = f.name

        try:
            config = {
                "mapping_csv_path": temp_path,
                "mapping_csv_delimiter": ",",
                "mapping_csv_uid_col": "orgUnit_uid",
                "mapping_csv_code_col": "custom_code",
            }

            result = load_csv_mapping(config)

            assert result == {"abc": "CODE1"}
        finally:
            Path(temp_path).unlink()

    def test_load_csv_mapping_resolves_relative_path_against_package_dir(self):
        """A relative CSV path also resolves against the mediator package dir.

        'MAPPING_CSV_PATH=mappings/orgunit_mapping.csv' must keep working no
        matter which directory the mediator is invoked from.
        """
        from core.mapping import load_csv_mapping

        package_dir = Path(__file__).resolve().parent.parent
        csv_name = "mappings/orgunit_mapping.csv"
        assert (package_dir / csv_name).exists(), "expected the shipped orgunit mapping"

        # Simulate being invoked from an unrelated working directory
        with tempfile.TemporaryDirectory() as tmp:
            import os
            original_cwd = os.getcwd()
            os.chdir(tmp)
            try:
                config = {
                    "mapping_csv_path": csv_name,
                    "mapping_csv_delimiter": ",",
                    "mapping_csv_uid_col": "orgUnit_uid",
                    "mapping_csv_code_col": "custom_code",
                }

                result = load_csv_mapping(config)
            finally:
                os.chdir(original_cwd)

        assert len(result) > 0

    def test_load_csv_mapping_missing_columns_raises(self):
        """A CSV lacking the configured columns is an error, not an empty map.

        Silently returning {} would make the mediator fall back to a DHIS2
        organisationUnits fetch even though a CSV was explicitly configured.
        """
        from core.mapping import load_csv_mapping
        from core.mapping import MappingConfigurationError

        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            f.write("something,else\n")
            f.write("abc,CODE1\n")
            temp_path = f.name

        try:
            config = {
                "mapping_csv_path": temp_path,
                "mapping_csv_delimiter": ",",
                "mapping_csv_uid_col": "orgUnit_uid",
                "mapping_csv_code_col": "custom_code",
            }

            with pytest.raises(MappingConfigurationError) as exc:
                load_csv_mapping(config)

            assert "orgUnit_uid" in str(exc.value)
        finally:
            Path(temp_path).unlink()

    def test_load_csv_mapping_missing_file_raises(self):
        """A configured CSV path that does not exist is an error."""
        from core.mapping import load_csv_mapping
        from core.mapping import MappingConfigurationError

        config = {
            "mapping_csv_path": "/nonexistent/path.csv",
            "mapping_csv_delimiter": ",",
            "mapping_csv_uid_col": "orgUnit_uid",
            "mapping_csv_code_col": "custom_code",
        }

        with pytest.raises(MappingConfigurationError):
            load_csv_mapping(config)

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
        assert "organisationUnits" in call_args[0][0]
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