"""
Tests for core.mapping_store - versioned mapping store (atomic CSV swap,
sha256, history, rollback, validation).
"""

import hashlib
import os
import sqlite3
from unittest.mock import patch

import pytest

from core.mapping_store import (
    compute_sha256,
    validate_mapping_content,
    upload_mapping,
    get_active_version,
    list_versions,
    rollback_mapping,
    MappingStoreError,
)


@pytest.fixture
def env(tmp_path):
    db_path = str(tmp_path / "mapping_store.db")
    mappings_dir = str(tmp_path / "mappings")
    os.makedirs(mappings_dir, exist_ok=True)
    return db_path, mappings_dir


VALID_ORGUNIT = "orgunit_uid,custom_code\nTXOrkshA5jJ,LTYASO001\nhzc0KeiErBl,LTDEAN001\n"
VALID_DATAELEMENT = "dhis2_id,sigec_id\nDE01,SE01\nDE02,SE02\n"
VALID_OPTION = "dhis2_option_code,sigec_option_code\nOC01,OS01\nOC02,OS02\n"


class TestComputeSha256:
    def test_returns_sha256_hex(self):
        content = b"hello"
        expected = hashlib.sha256(content).hexdigest()
        assert compute_sha256(content) == expected

    def test_different_content_different_hash(self):
        assert compute_sha256(b"a") != compute_sha256(b"b")


class TestValidateMappingContent:
    def test_valid_orgunit_returns_no_errors(self):
        assert validate_mapping_content('orgunit', VALID_ORGUNIT) == []

    def test_valid_dataelement_returns_no_errors(self):
        assert validate_mapping_content('dataelement', VALID_DATAELEMENT) == []

    def test_valid_option_returns_no_errors(self):
        assert validate_mapping_content('option', VALID_OPTION) == []

    def test_missing_columns_orgunit(self):
        errors = validate_mapping_content('orgunit', "orgunit_uid\nTXOrkshA5jJ\n")
        assert any('custom_code' in e for e in errors)
        assert any('orgunit_uid' in e for e in errors) or len(errors) >= 1

    def test_missing_columns_dataelement(self):
        errors = validate_mapping_content('dataelement', "dhis2_id\nDE01\n")
        assert any('sigec_id' in e for e in errors)

    def test_duplicate_uid_orgunit(self):
        dup = "orgunit_uid,custom_code\nTXOrkshA5jJ,LTYASO001\nTXOrkshA5jJ,LTDEAN001\n"
        errors = validate_mapping_content('orgunit', dup)
        assert any('duplicate' in e.lower() for e in errors)

    def test_invalid_bunec_code(self):
        bad = "orgunit_uid,custom_code\nTXOrkshA5jJ,not-a-bunec-code!\n"
        errors = validate_mapping_content('orgunit', bad)
        assert any('bunec' in e.lower() or 'pattern' in e.lower() for e in errors)

    def test_empty_content(self):
        errors = validate_mapping_content('orgunit', "")
        assert len(errors) >= 1

    def test_unknown_mapping_type(self):
        errors = validate_mapping_content('unknown_type', VALID_ORGUNIT)
        assert len(errors) >= 1


class TestUploadMapping:
    def test_upload_creates_version_and_writes_csv(self, env):
        db_path, mappings_dir = env
        version_id = upload_mapping(
            db_path, mappings_dir, 'orgunit', 'orgunit_mapping.csv',
            VALID_ORGUNIT, 'admin',
        )

        assert isinstance(version_id, str) and version_id.startswith('orgunit_')

        # Active CSV written
        active_path = os.path.join(mappings_dir, 'orgunit_mapping.csv')
        assert os.path.exists(active_path)
        with open(active_path) as f:
            assert f.read() == VALID_ORGUNIT

        # Versioned CSV written
        versioned_path = os.path.join(mappings_dir, 'versions', 'orgunit', f'{version_id}.csv')
        assert os.path.exists(versioned_path)

    def test_get_active_version_returns_uploaded(self, env):
        db_path, mappings_dir = env
        version_id = upload_mapping(
            db_path, mappings_dir, 'orgunit', 'orgunit_mapping.csv',
            VALID_ORGUNIT, 'admin',
        )

        active = get_active_version(db_path, 'orgunit')
        assert active is not None
        assert active['version_id'] == version_id
        assert active['mapping_type'] == 'orgunit'
        assert active['is_active'] == 1
        assert active['created_by'] == 'admin'

    def test_list_versions_returns_ordered(self, env):
        db_path, mappings_dir = env
        v1 = upload_mapping(db_path, mappings_dir, 'orgunit', 'orgunit_mapping.csv', VALID_ORGUNIT, 'admin')
        v2 = upload_mapping(db_path, mappings_dir, 'orgunit', 'orgunit_mapping.csv', VALID_ORGUNIT, 'admin')

        versions = list_versions(db_path, 'orgunit')
        assert len(versions) == 2
        # newest first
        assert versions[0]['version_id'] == v2
        assert versions[1]['version_id'] == v1

    def test_upload_rejects_invalid_content(self, env):
        db_path, mappings_dir = env
        with pytest.raises(MappingStoreError):
            upload_mapping(db_path, mappings_dir, 'orgunit', 'orgunit_mapping.csv', "bad\n", 'admin')

    def test_upload_marks_previous_inactive(self, env):
        db_path, mappings_dir = env
        v1 = upload_mapping(db_path, mappings_dir, 'orgunit', 'orgunit_mapping.csv', VALID_ORGUNIT, 'admin')
        upload_mapping(db_path, mappings_dir, 'orgunit', 'orgunit_mapping.csv', VALID_ORGUNIT, 'admin')

        v1_row = get_active_version(db_path, 'orgunit')
        assert v1_row['version_id'] != v1  # v1 no longer active

        versions = {v['version_id']: v for v in list_versions(db_path, 'orgunit')}
        assert versions[v1]['is_active'] == 0


class TestRollbackMapping:
    def test_rollback_reactivates_previous_version(self, env):
        db_path, mappings_dir = env
        v1 = upload_mapping(db_path, mappings_dir, 'orgunit', 'orgunit_mapping.csv', VALID_ORGUNIT, 'admin')
        content2 = "orgunit_uid,custom_code\nNEWUID,NEWCODE001\n"
        v2 = upload_mapping(db_path, mappings_dir, 'orgunit', 'orgunit_mapping.csv', content2, 'admin')

        rollback_mapping(db_path, mappings_dir, 'orgunit', v1, 'admin')

        active = get_active_version(db_path, 'orgunit')
        assert active['version_id'] == v1
        assert active['is_active'] == 1

        # Active CSV now has v1's content
        with open(os.path.join(mappings_dir, 'orgunit_mapping.csv')) as f:
            assert f.read() == VALID_ORGUNIT

    def test_rollback_writes_versioned_csv_to_active(self, env):
        db_path, mappings_dir = env
        v1 = upload_mapping(db_path, mappings_dir, 'orgunit', 'orgunit_mapping.csv', VALID_ORGUNIT, 'admin')
        content2 = "orgunit_uid,custom_code\nNEWUID,NEWCODE001\n"
        v2 = upload_mapping(db_path, mappings_dir, 'orgunit', 'orgunit_mapping.csv', content2, 'admin')

        rollback_mapping(db_path, mappings_dir, 'orgunit', v1, 'admin')

        versioned_path = os.path.join(mappings_dir, 'versions', 'orgunit', f'{v1}.csv')
        with open(versioned_path) as f:
            rolled_back_content = f.read()
        assert rolled_back_content == VALID_ORGUNIT

    def test_rollback_unknown_version_raises(self, env):
        db_path, mappings_dir = env
        with pytest.raises(MappingStoreError):
            rollback_mapping(db_path, mappings_dir, 'orgunit', 'nonexistent-version', 'admin')
