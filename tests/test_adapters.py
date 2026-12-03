"""
Unit tests for the OpenHIM and openfn adapters.

Focus: the org unit mapping source contract. When MAPPING_CSV_PATH is
configured the mediator must transform orgUnit straight from the CSV instead
of fetching the orgUnit attribute mapping. CEC values are independent and are
still resolved from DHIS2 when TRANSFORM_CEC is enabled.
"""

import copy
import json
from unittest.mock import MagicMock, patch

import pytest


SAMPLE_EVENTS = [
    {
        "event": "evt001",
        "orgUnit": "TXOrkshA5jJ",
        "orgUnitName": "Health Facility A",
        "occurredAt": "2025-11-01T10:00:00.000",
        "dataValues": [{"dataElement": "de1", "value": "100"}],
    }
]


def make_client(recorder, org_units=None):
    """Build a mock DHIS2 client that records every endpoint it is asked for."""
    client = MagicMock()
    org_units = org_units or []

    def mock_get(endpoint, params=None):
        recorder.append(endpoint)
        if "events" in endpoint:
            # transform_events mutates events in place, so hand out fresh copies
            return {"instances": copy.deepcopy(SAMPLE_EVENTS)}
        return {"organisationUnits": copy.deepcopy(org_units)}

    client.get.side_effect = mock_get
    return client


@pytest.fixture
def csv_file(tmp_path):
    """A CSV using the lowercase 'orgunit_uid' header, as shipped in mappings/."""
    path = tmp_path / "orgunit_mapping.csv"
    path.write_text("orgunit_uid,custom_code\nTXOrkshA5jJ,LTYASO001\n")
    return str(path)


class TestOpenHimAdapterMappingSource:
    """Contract: a configured CSV is the only source of the org unit mapping."""

    def test_configured_csv_skips_dhis2_orgunit_fetch(self, csv_file):
        """No organisationUnits request is made for the orgUnit mapping."""
        from adapters.openhim_adapter import run_mediator

        recorder = []
        client = make_client(recorder)

        config_overrides = {
            "mapping_csv_path": csv_file,
            "events_query_params": "orgUnit=cfCqpzvsgXZ",
            "dhis2_user": "u",
            "dhis2_pass": "p",
            "sync_duplicate_mode": "skip",
            "transform_cec": False,
        }

        with patch("adapters.openhim_adapter.DHIS2Client.from_config", return_value=client):
            with patch("adapters.openhim_adapter.load_dotenv", return_value={}):
                exit_code = run_mediator(config_overrides)

        assert exit_code == 0
        assert not any("organisationUnits" in ep for ep in recorder), \
            f"DHIS2 org unit fetch must not happen when a CSV is configured: {recorder}"

    def test_configured_csv_still_resolves_cec_from_dhis2(self, csv_file, capsys):
        """CEC is resolved from DHIS2 even when orgUnit mapping comes from CSV."""
        from adapters.openhim_adapter import run_mediator

        recorder = []
        org_units = [
            {
                "id": "TXOrkshA5jJ",
                "attributeValues": [
                    {"attribute": {"id": "cecAttr", "code": "cec"}, "value": "CEC-A"}
                ],
            }
        ]
        client = make_client(recorder, org_units=org_units)

        config_overrides = {
            "mapping_csv_path": csv_file,
            "events_query_params": "orgUnit=cfCqpzvsgXZ",
            "dhis2_user": "u",
            "dhis2_pass": "p",
            "sync_duplicate_mode": "skip",
            "transform_cec": True,
            "cec_attribute_code": "cec",
        }

        with patch("adapters.openhim_adapter.DHIS2Client.from_config", return_value=client):
            with patch("adapters.openhim_adapter.load_dotenv", return_value={}):
                exit_code = run_mediator(config_overrides)

        assert exit_code == 0
        assert any("organisationUnits" in ep for ep in recorder)

        result = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
        assert result["events"][0]["orgUnit"] == "LTYASO001"
        assert result["events"][0]["cec"] == "CEC-A"
        assert result["metadata"]["cecReplacedCount"] == 1

    def test_configured_csv_transforms_orgunit_from_csv(self, csv_file, capsys):
        """The orgUnit is replaced with the CSV custom code."""
        from adapters.openhim_adapter import run_mediator

        recorder = []
        client = make_client(recorder)

        config_overrides = {
            "mapping_csv_path": csv_file,
            "events_query_params": "orgUnit=cfCqpzvsgXZ",
            "dhis2_user": "u",
            "dhis2_pass": "p",
            "sync_duplicate_mode": "skip",
            "transform_cec": False,
        }

        with patch("adapters.openhim_adapter.DHIS2Client.from_config", return_value=client):
            with patch("adapters.openhim_adapter.load_dotenv", return_value={}):
                run_mediator(config_overrides)

        result = json.loads(capsys.readouterr().out.strip().splitlines()[-1])

        assert result["events"][0]["orgUnit"] == "LTYASO001"
        assert result["metadata"]["replacedCount"] == 1
        assert result["metadata"]["missingCount"] == 0

    def test_no_csv_configured_fetches_orgunits_from_dhis2(self):
        """Without a CSV the mediator falls back to the DHIS2 attribute fetch."""
        from adapters.openhim_adapter import run_mediator

        recorder = []
        client = make_client(recorder)

        config_overrides = {
            "mapping_csv_path": "",
            "events_query_params": "orgUnit=cfCqpzvsgXZ",
            "dhis2_user": "u",
            "dhis2_pass": "p",
        }

        with patch("adapters.openhim_adapter.DHIS2Client.from_config", return_value=client):
            with patch("adapters.openhim_adapter.load_dotenv", return_value={}):
                run_mediator(config_overrides)

        assert any("organisationUnits" in ep for ep in recorder), \
            f"expected a DHIS2 org unit fetch when no CSV is configured: {recorder}"

    def test_broken_csv_is_reported_and_does_not_fall_back(self, tmp_path, capsys):
        """A broken CSV is an error - it must not silently fall back to DHIS2."""
        from adapters.openhim_adapter import run_mediator

        broken = tmp_path / "broken.csv"
        broken.write_text("wrong_header,wrong_header2\nabc,def\n")

        recorder = []
        client = make_client(recorder)

        config_overrides = {
            "mapping_csv_path": str(broken),
            "events_query_params": "orgUnit=cfCqpzvsgXZ",
            "dhis2_user": "u",
            "dhis2_pass": "p",
        }

        with patch("adapters.openhim_adapter.DHIS2Client.from_config", return_value=client):
            with patch("adapters.openhim_adapter.load_dotenv", return_value={}):
                exit_code = run_mediator(config_overrides)

        assert exit_code == 1
        result = json.loads(capsys.readouterr().out.strip().splitlines()[-1])
        assert "error" in result
        assert not any("organisationUnits" in ep for ep in recorder)


class TestOpenFnAdapterMappingSource:
    """The openfn adapter follows the same contract as the OpenHIM adapter."""

    def test_configured_csv_skips_dhis2_orgunit_fetch(self, csv_file):
        """No organisationUnits request is made for the orgUnit mapping."""
        from adapters.openfn_adapter import run_openfn_job

        recorder = []
        client = make_client(recorder)

        configuration = {
            "MAPPING_CSV_PATH": csv_file,
            "EVENTS_QUERY_PARAMS": "orgUnit=cfCqpzvsgXZ",
            "DHIS2_USER": "u",
            "DHIS2_PASS": "p",
            "SYNC_DUPLICATE_MODE": "skip",
            "TRANSFORM_CEC": False,
        }

        with patch("adapters.openfn_adapter.DHIS2Client.from_config", return_value=client):
            with patch("adapters.openfn_adapter.load_dotenv", return_value={}):
                new_state = run_openfn_job({}, configuration)

        assert not any("organisationUnits" in ep for ep in recorder), \
            f"DHIS2 org unit fetch must not happen when a CSV is configured: {recorder}"
        assert new_state["data"][0]["orgUnit"] == "LTYASO001"

    def test_string_false_disables_cec(self, csv_file):
        """OpenFn string flags like 'false' must disable CEC."""
        from adapters.openfn_adapter import run_openfn_job

        recorder = []
        client = make_client(recorder)

        configuration = {
            "MAPPING_CSV_PATH": csv_file,
            "EVENTS_QUERY_PARAMS": "orgUnit=cfCqpzvsgXZ",
            "DHIS2_USER": "u",
            "DHIS2_PASS": "p",
            "SYNC_DUPLICATE_MODE": "skip",
            "TRANSFORM_CEC": "false",
        }

        with patch("adapters.openfn_adapter.DHIS2Client.from_config", return_value=client):
            with patch("adapters.openfn_adapter.load_dotenv", return_value={}):
                run_openfn_job({}, configuration)

        assert not any("organisationUnits" in ep for ep in recorder)

    def test_configured_csv_still_resolves_cec_from_dhis2(self, csv_file):
        """CEC is resolved from DHIS2 even when orgUnit mapping comes from CSV."""
        from adapters.openfn_adapter import run_openfn_job

        recorder = []
        org_units = [
            {
                "id": "TXOrkshA5jJ",
                "attributeValues": [
                    {"attribute": {"id": "cecAttr", "code": "cec"}, "value": "CEC-A"}
                ],
            }
        ]
        client = make_client(recorder, org_units=org_units)

        configuration = {
            "MAPPING_CSV_PATH": csv_file,
            "EVENTS_QUERY_PARAMS": "orgUnit=cfCqpzvsgXZ",
            "DHIS2_USER": "u",
            "DHIS2_PASS": "p",
            "SYNC_DUPLICATE_MODE": "skip",
            "TRANSFORM_CEC": True,
            "CEC_ATTRIBUTE_CODE": "cec",
        }

        with patch("adapters.openfn_adapter.DHIS2Client.from_config", return_value=client):
            with patch("adapters.openfn_adapter.load_dotenv", return_value={}):
                new_state = run_openfn_job({}, configuration)

        assert any("organisationUnits" in ep for ep in recorder)
        assert new_state["data"][0]["orgUnit"] == "LTYASO001"
        assert new_state["data"][0]["cec"] == "CEC-A"

    def test_events_in_state_skip_all_dhis2_requests(self, csv_file):
        """With CEC disabled, events in state trigger no DHIS2 request."""
        from adapters.openfn_adapter import run_openfn_job

        recorder = []
        client = make_client(recorder)

        configuration = {
            "MAPPING_CSV_PATH": csv_file,
            "EVENTS_QUERY_PARAMS": "orgUnit=cfCqpzvsgXZ",
            "DHIS2_USER": "u",
            "DHIS2_PASS": "p",
            "SYNC_DUPLICATE_MODE": "skip",
            "TRANSFORM_CEC": False,
        }
        state = {"data": list(SAMPLE_EVENTS)}

        with patch("adapters.openfn_adapter.DHIS2Client.from_config", return_value=client):
            with patch("adapters.openfn_adapter.load_dotenv", return_value={}):
                new_state = run_openfn_job(state, configuration)

        assert recorder == []
        assert new_state["data"][0]["orgUnit"] == "LTYASO001"
