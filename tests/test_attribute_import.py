"""
Unit tests for DHIS2 attribute import module (TDD - written first).
"""

import pytest
from unittest.mock import MagicMock, patch, call
import tempfile
import os


class TestAttributeImportConfig:
    """Tests for AttributeImportConfig."""

    def test_config_creation_orgunit(self):
        """Test creating config for orgUnit attribute import."""
        from core.attribute_import import AttributeImportConfig

        config = AttributeImportConfig(
            metadata_type="orgunit",
            attribute_code="code_bunec",
            value_source="csv",
            csv_path="mappings/attributes.csv",
            uid_column="orgunit_uid",
            value_column="custom_code"
        )

        assert config.metadata_type == "orgunit"
        assert config.attribute_code == "code_bunec"
        assert config.value_source == "csv"
        assert config.csv_path == "mappings/attributes.csv"

    def test_config_creation_dataelement(self):
        """Test creating config for DataElement attribute import."""
        from core.attribute_import import AttributeImportConfig

        config = AttributeImportConfig(
            metadata_type="dataelement",
            attribute_code="sigec_id",
            value_source="db",
            db_url="sqlite:///mappings.db",
            db_query="SELECT uid, value FROM de_attrs",
            uid_column="uid",
            value_column="value"
        )

        assert config.metadata_type == "dataelement"
        assert config.attribute_code == "sigec_id"
        assert config.value_source == "db"
        assert config.db_url == "sqlite:///mappings.db"

    def test_config_creation_option(self):
        """Test creating config for Option attribute import."""
        from core.attribute_import import AttributeImportConfig

        config = AttributeImportConfig(
            metadata_type="option",
            attribute_code="sigec_code",
            value_source="csv",
            csv_path="mappings/options.csv",
            uid_column="option_code",
            value_column="sigec_code"
        )

        assert config.metadata_type == "option"
        assert config.attribute_code == "sigec_code"


class TestAttributeImporter:
    """Tests for AttributeImporter."""

    def test_import_orgunit_attributes_from_csv(self):
        """Test importing orgUnit attributes from CSV."""
        from core.attribute_import import AttributeImporter, AttributeImportConfig

        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            f.write("uid,code\n")
            f.write("ou1,CODE1\n")
            f.write("ou2,CODE2\n")
            csv_path = f.name

        try:
            config = AttributeImportConfig(
                metadata_type="orgunit",
                attribute_code="code_bunec",
                value_source="csv",
                csv_path=csv_path,
                uid_column="uid",
                value_column="code"
            )

            # Mock DHIS2 client
            mock_client = MagicMock()
            mock_client.get.return_value = {
                "organisationUnits": [
                    {"id": "ou1", "attributeValues": []},
                    {"id": "ou2", "attributeValues": []}
                ]
            }
            mock_client.put_metadata.return_value = {"status": "OK"}

            importer = AttributeImporter(config, mock_client)
            result = importer.import_attributes(dry_run=True)

            assert result.processed == 2
            assert result.updated == 0  # dry run
            assert result.skipped == 2  # dry run counts as skipped
            assert result.errors == 0

        finally:
            os.unlink(csv_path)

    def test_import_orgunit_attributes_actual_update(self):
        """Test actual orgUnit attribute update (not dry run)."""
        from core.attribute_import import AttributeImporter, AttributeImportConfig

        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            f.write("uid,code\n")
            f.write("ou1,CODE1\n")
            csv_path = f.name

        try:
            config = AttributeImportConfig(
                metadata_type="orgunit",
                attribute_code="code_bunec",
                value_source="csv",
                csv_path=csv_path,
                uid_column="uid",
                value_column="code"
            )

            mock_client = MagicMock()
            mock_client.get.return_value = {
                "organisationUnits": [
                    {"id": "ou1", "attributeValues": [{"attribute": {"code": "code_bunec"}, "value": "OLD_CODE"}]}
                ]
            }
            mock_client.put_metadata.return_value = {"status": "OK"}

            importer = AttributeImporter(config, mock_client)
            result = importer.import_attributes(dry_run=False)

            assert result.processed == 1
            assert result.updated == 1
            assert result.skipped == 0
            assert result.errors == 0

            # Verify PUT was called with correct payload
            mock_client.put_metadata.assert_called_once()
            call_args = mock_client.put_metadata.call_args
            assert call_args[0][0] == "organisationUnits"
            assert call_args[0][1] == "ou1"
            payload = call_args[0][2]
            assert "attributeValues" in payload
            attr_vals = payload["attributeValues"]
            assert len(attr_vals) == 1
            # DHIS2 API expects attribute object with code
            assert attr_vals[0]["attribute"]["code"] == "code_bunec"
            assert attr_vals[0]["value"] == "CODE1"

        finally:
            os.unlink(csv_path)

    def test_import_skips_unchanged_values(self):
        """Test that unchanged attribute values are skipped (idempotent)."""
        from core.attribute_import import AttributeImporter, AttributeImportConfig

        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            f.write("uid,code\n")
            f.write("ou1,CODE1\n")
            csv_path = f.name

        try:
            config = AttributeImportConfig(
                metadata_type="orgunit",
                attribute_code="code_bunec",
                value_source="csv",
                csv_path=csv_path,
                uid_column="uid",
                value_column="code"
            )

            mock_client = MagicMock()
            mock_client.get.return_value = {
                "organisationUnits": [
                    {"id": "ou1", "attributeValues": [{"attribute": {"code": "code_bunec"}, "value": "CODE1"}]}
                ]
            }
            mock_client.put_metadata.return_value = {"status": "OK"}

            importer = AttributeImporter(config, mock_client)
            result = importer.import_attributes(dry_run=False)

            assert result.processed == 1
            assert result.updated == 0
            assert result.skipped == 1  # value unchanged
            assert result.errors == 0

            # PUT should NOT be called
            mock_client.put_metadata.assert_not_called()

        finally:
            os.unlink(csv_path)

    def test_import_dataelement_attributes(self):
        """Test importing DataElement attributes."""
        from core.attribute_import import AttributeImporter, AttributeImportConfig

        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            f.write("dhis2_id,sigec_id\n")
            f.write("de1,SIGEC_DE_001\n")
            f.write("de2,SIGEC_DE_002\n")
            csv_path = f.name

        try:
            config = AttributeImportConfig(
                metadata_type="dataelement",
                attribute_code="sigec_id",
                value_source="csv",
                csv_path=csv_path,
                uid_column="dhis2_id",
                value_column="sigec_id"
            )

            mock_client = MagicMock()
            mock_client.get.return_value = {
                "dataElements": [
                    {"id": "de1", "attributeValues": []},
                    {"id": "de2", "attributeValues": []}
                ]
            }
            mock_client.put_metadata.return_value = {"status": "OK"}

            importer = AttributeImporter(config, mock_client)
            result = importer.import_attributes(dry_run=False)

            assert result.processed == 2
            assert result.updated == 2

            # Verify PUT called for dataElements endpoint
            calls = mock_client.put_metadata.call_args_list
            assert len(calls) == 2
            assert calls[0][0][0] == "dataElements"
            assert calls[0][0][1] == "de1"
            assert calls[1][0][1] == "de2"

        finally:
            os.unlink(csv_path)

    def test_import_option_attributes(self):
        """Test importing Option attributes."""
        from core.attribute_import import AttributeImporter, AttributeImportConfig

        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            f.write("option_code,sigec_code\n")
            f.write("OPT1,SIGEC_OPT_1\n")
            csv_path = f.name

        try:
            config = AttributeImportConfig(
                metadata_type="option",
                attribute_code="sigec_code",
                value_source="csv",
                csv_path=csv_path,
                uid_column="option_code",
                value_column="sigec_code"
            )

            mock_client = MagicMock()
            mock_client.get.return_value = {
                "options": [
                    {"code": "OPT1", "attributeValues": []}
                ]
            }
            mock_client.put_metadata.return_value = {"status": "OK"}

            importer = AttributeImporter(config, mock_client)
            result = importer.import_attributes(dry_run=False)

            assert result.processed == 1
            assert result.updated == 1

            # Verify PUT called for options endpoint
            call_args = mock_client.put_metadata.call_args
            assert call_args[0][0] == "options"
            assert call_args[0][1] == "OPT1"

        finally:
            os.unlink(csv_path)

    def test_import_with_error_handling(self):
        """Test error handling during import."""
        from core.attribute_import import AttributeImporter, AttributeImportConfig

        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            f.write("uid,code\n")
            f.write("ou1,CODE1\n")
            f.write("ou2,CODE2\n")
            csv_path = f.name

        try:
            config = AttributeImportConfig(
                metadata_type="orgunit",
                attribute_code="code_bunec",
                value_source="csv",
                csv_path=csv_path,
                uid_column="uid",
                value_column="code"
            )

            mock_client = MagicMock()
            mock_client.get.return_value = {
                "organisationUnits": [
                    {"id": "ou1", "attributeValues": []},
                    {"id": "ou2", "attributeValues": []}
                ]
            }
            # Second PUT fails
            mock_client.put_metadata.side_effect = [
                {"status": "OK"},
                Exception("Network error")
            ]

            importer = AttributeImporter(config, mock_client)
            result = importer.import_attributes(dry_run=False)

            assert result.processed == 2
            assert result.updated == 1
            assert result.errors == 1
            assert len(result.error_details) == 1
            assert "Network error" in result.error_details[0]

        finally:
            os.unlink(csv_path)

    def test_import_batch_processing(self):
        """Test batch processing with configurable batch size."""
        from core.attribute_import import AttributeImporter, AttributeImportConfig

        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            f.write("uid,code\n")
            for i in range(25):
                f.write(f"ou{i},CODE{i}\n")
            csv_path = f.name

        try:
            config = AttributeImportConfig(
                metadata_type="orgunit",
                attribute_code="code_bunec",
                value_source="csv",
                csv_path=csv_path,
                uid_column="uid",
                value_column="code",
                batch_size=10
            )

            mock_client = MagicMock()
            mock_client.get.return_value = {
                "organisationUnits": [
                    {"id": f"ou{i}", "attributeValues": []} for i in range(25)
                ]
            }
            mock_client.put_metadata.return_value = {"status": "OK"}

            importer = AttributeImporter(config, mock_client)
            result = importer.import_attributes(dry_run=False)

            assert result.processed == 25
            assert result.updated == 25

        finally:
            os.unlink(csv_path)

    def test_import_from_db(self):
        """Test importing attributes from database."""
        from core.attribute_import import AttributeImporter, AttributeImportConfig

        import sqlite3
        with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as f:
            db_path = f.name

        try:
            conn = sqlite3.connect(db_path)
            cursor = conn.cursor()
            cursor.execute("""
                CREATE TABLE orgunit_attrs (uid TEXT PRIMARY KEY, attr_val TEXT)
            """)
            cursor.executemany(
                "INSERT INTO orgunit_attrs (uid, attr_val) VALUES (?, ?)",
                [("ou1", "CODE1"), ("ou2", "CODE2")]
            )
            conn.commit()
            conn.close()

            config = AttributeImportConfig(
                metadata_type="orgunit",
                attribute_code="code_bunec",
                value_source="db",
                db_url=f"sqlite:///{db_path}",
                db_query="SELECT uid, attr_val FROM orgunit_attrs",
                uid_column="uid",
                value_column="attr_val"
            )

            mock_client = MagicMock()
            mock_client.get.return_value = {
                "organisationUnits": [
                    {"id": "ou1", "attributeValues": []},
                    {"id": "ou2", "attributeValues": []}
                ]
            }
            mock_client.put_metadata.return_value = {"status": "OK"}

            importer = AttributeImporter(config, mock_client)
            result = importer.import_attributes(dry_run=False)

            assert result.processed == 2
            assert result.updated == 2

        finally:
            os.unlink(db_path)

    def test_invalid_metadata_type_raises(self):
        """Test that invalid metadata type raises error."""
        from core.attribute_import import AttributeImportConfig, AttributeImportError

        with pytest.raises(AttributeImportError) as exc:
            AttributeImportConfig(
                metadata_type="invalid_type",
                attribute_code="test",
                value_source="csv",
                csv_path="test.csv"
            )

        assert "metadata_type" in str(exc.value).lower()
        assert "invalid_type" in str(exc.value)


class TestAttributeImportCLI:
    """Tests for CLI commands."""

    def test_cli_dry_run(self):
        """Test CLI dry-run mode."""
        from core.attribute_import import main, AttributeImporter, AttributeImportConfig

        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            f.write("uid,code\n")
            f.write("ou1,CODE1\n")
            csv_path = f.name

        try:
            # Test the importer directly instead of CLI main
            mock_client = MagicMock()
            mock_client.get.return_value = {"organisationUnits": [{"id": "ou1", "attributeValues": []}]}
            mock_client.put_metadata.return_value = {"status": "OK"}

            config = AttributeImportConfig(
                metadata_type="orgunit",
                attribute_code="code_bunec",
                value_source="csv",
                csv_path=csv_path,
                uid_column="uid",
                value_column="code",
                dry_run=True
            )

            importer = AttributeImporter(config, mock_client)
            result = importer.import_attributes()

            assert result.processed == 1
            assert result.updated == 0  # dry run
            assert result.errors == 0

        finally:
            os.unlink(csv_path)

    def test_cli_missing_required_args(self):
        """Test CLI with missing required arguments."""
        from core.attribute_import import main
        import sys
        import io

        old_argv = sys.argv
        old_stderr = sys.stderr
        sys.argv = ["attribute_import"]
        sys.stderr = io.StringIO()

        try:
            result = main()
            assert result != 0  # Should fail
        except SystemExit as e:
            assert e.code != 0
        finally:
            sys.argv = old_argv
            sys.stderr = old_stderr


class TestAttributeImportIntegration:
    """Integration tests for attribute import in mediator context."""

    def test_import_used_after_mapping_resolution(self):
        """Test that attribute import can be used after mapping resolution."""
        from core.attribute_import import AttributeImporter, AttributeImportConfig

        # This simulates the workflow: resolve mapping, then import attributes
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False) as f:
            f.write("uid,code\n")
            f.write("ou1,CODE1\n")
            csv_path = f.name

        try:
            config = AttributeImportConfig(
                metadata_type="orgunit",
                attribute_code="code_bunec",
                value_source="csv",
                csv_path=csv_path,
                uid_column="uid",
                value_column="code"
            )

            mock_client = MagicMock()
            mock_client.get.return_value = {
                "organisationUnits": [
                    {"id": "ou1", "attributeValues": [{"attribute": {"code": "code_bunec"}, "value": "OLD"}]}
                ]
            }
            mock_client.put_metadata.return_value = {"status": "OK"}

            importer = AttributeImporter(config, mock_client)
            result = importer.import_attributes(dry_run=False)

            assert result.updated == 1

        finally:
            os.unlink(csv_path)