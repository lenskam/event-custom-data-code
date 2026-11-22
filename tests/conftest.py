"""
Pytest configuration and shared fixtures for event-orgunit-custom-code tests.
"""

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest

# Test fixtures directory
FIXTURES_DIR = Path(__file__).parent / "fixtures"


@pytest.fixture
def sample_events():
    """Load sample events from fixture file."""
    with open(FIXTURES_DIR / "sample_events.json") as f:
        return json.load(f)["events"]


@pytest.fixture
def sample_mapping_csv():
    """Path to sample mapping CSV fixture."""
    return str(FIXTURES_DIR / "sample_mapping.csv")


@pytest.fixture
def sample_dhis2_responses():
    """Load sample DHIS2 responses from fixture file."""
    with open(FIXTURES_DIR / "sample_dhis2_responses.json") as f:
        return json.load(f)


@pytest.fixture
def mock_dhis2_client(sample_dhis2_responses):
    """Create a mock DHIS2Client that returns fixture data."""
    client = MagicMock()

    def mock_get(endpoint, params=None):
        if "organisationUnits" in endpoint or "orgUnits" in endpoint:
            return sample_dhis2_responses["orgUnits"]
        elif "events" in endpoint:
            return sample_dhis2_responses["events"]
        return {}

    client.get.side_effect = mock_get
    return client


@pytest.fixture
def fresh_mock_dhis2_client():
    """Create a fresh mock DHIS2Client with no predefined behavior."""
    return MagicMock()


@pytest.fixture
def sample_config():
    """Sample configuration dictionary."""
    return {
        "dhis2_base_url": "https://test.dhis2.org/api",
        "attribute_code": "code_bunec",
        "events_query_params": "program=test&orgUnit=test",
        "dhis2_user": "testuser",
        "dhis2_pass": "testpass",
        "mapping_csv_path": "",
        "mapping_csv_delimiter": ",",
        "mapping_csv_uid_col": "orgUnit_uid",
        "mapping_csv_code_col": "custom_code",
        # Phase 5: CEC
        "cec_attribute_code": "cec",
        "transform_cec": True,
        # Phase 6: DataElement & Option
        "dataelement_mapping_csv_path": "",
        "dataelement_mapping_csv_delimiter": ",",
        "dataelement_mapping_dhis2_col": "dhis2_id",
        "dataelement_mapping_sigec_col": "sigec_id",
        "transform_dataelements": True,
        "option_mapping_csv_path": "",
        "option_mapping_csv_delimiter": ",",
        "option_mapping_dhis2_col": "dhis2_option_code",
        "option_mapping_sigec_col": "sigec_option_code",
        "transform_options": True,
    }


@pytest.fixture
def sample_attr_map():
    """Sample attribute map for testing."""
    return {
        "cfCqpzvsgXZ": "BUNEC001",
        "O6uvpzGd5pu": "BUNEC002",
        "fdc6uOvgoji": "BUNEC003",
        "lc3eMKPLqoK": "BUNEC004",
    }


@pytest.fixture
def sample_cec_map():
    """Sample CEC map for testing."""
    return {
        "cfCqpzvsgXZ": "CEC001",
        "O6uvpzGd5pu": "CEC002",
        "fdc6uOvgoji": "CEC003",
    }


@pytest.fixture
def sample_dataelement_map():
    """Sample DataElement map for testing."""
    return {
        "de1": "SIGEC_DE_001",
        "de2": "SIGEC_DE_002",
    }


@pytest.fixture
def sample_option_map():
    """Sample Option map for testing."""
    return {
        "ANC1": "SIGEC_ANC_1",
        "DEL1": "SIGEC_DEL_1",
    }