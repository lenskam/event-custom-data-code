"""
Tests for the HTTP adapter used by OpenHIM channel routing.

The HTTP layer must validate requests strictly, expose a health endpoint, and
delegate execution to the existing mediator core without printing to stdout.
"""

import json
import threading
from http.client import HTTPConnection
from unittest.mock import patch

import pytest

from adapters.http_adapter import (
    RequestValidationError,
    build_config_overrides,
    create_server,
)


@pytest.fixture
def http_server():
    server = create_server(host='127.0.0.1', port=0)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    try:
        yield server
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def request(server, method, path, body=None, raw_body=None):
    host, port = server.server_address[:2]
    connection = HTTPConnection(host, port, timeout=3)

    payload = raw_body
    headers = {'Content-Type': 'application/json'}
    if body is not None:
        payload = json.dumps(body).encode('utf-8')

    try:
        connection.request(method, path, body=payload, headers=headers)
        response = connection.getresponse()
        response_body = response.read().decode('utf-8')
        return response.status, json.loads(response_body)
    finally:
        connection.close()


class TestBuildConfigOverrides:
    def test_accepts_safe_query_and_transform_keys(self):
        overrides = build_config_overrides({
            'config': {
                'events_query_params': 'orgUnit=abc',
                'event_query_default': 'program=xyz',
                'page_size': 250,
                'transform_cec': False,
                'transform_dataelements': 'true',
                'transform_options': True,
                'sync_duplicate_mode': 'update',
                'validate_input': True,
                'validate_output': 'false',
                'validation_strict': True,
                'validation_rules_path': '/path/to/rules.json',
            }
        })

        assert overrides == {
            'events_query_params': 'orgUnit=abc',
            'event_query_default': 'program=xyz',
            'page_size': '250',
            'transform_cec': False,
            'transform_dataelements': True,
            'transform_options': True,
            'sync_duplicate_mode': 'update',
            'validate_input': True,
            'validate_output': False,
            'validation_strict': True,
            'validation_rules_path': '/path/to/rules.json',
        }

    def test_accepts_uppercase_environment_style_keys(self):
        overrides = build_config_overrides({
            'EVENTS_QUERY_PARAMS': 'orgUnit=abc',
            'PAGE_SIZE': '250',
            'TRANSFORM_CEC': 'false',
            'VALIDATE_INPUT': 'true',
            'VALIDATION_STRICT': 'true',
        })

        assert overrides == {
            'events_query_params': 'orgUnit=abc',
            'page_size': '250',
            'transform_cec': False,
            'validate_input': True,
            'validation_strict': True,
            'sync_duplicate_mode': 'skip',
        }

    def test_rejects_alias_and_lowercase_key_for_same_setting(self):
        with pytest.raises(RequestValidationError, match='more than once'):
            build_config_overrides({
                'events_query_params': 'orgUnit=abc',
                'EVENTS_QUERY_PARAMS': 'orgUnit=xyz',
            })

    def test_empty_payload_defaults_to_non_interactive_duplicate_mode(self):
        assert build_config_overrides({}) == {'sync_duplicate_mode': 'skip'}

    def test_rejects_prompt_duplicate_mode(self):
        with pytest.raises(RequestValidationError, match='prompt'):
            build_config_overrides({'sync_duplicate_mode': 'prompt'})

    def test_rejects_credentials_and_server_controlled_keys(self):
        with pytest.raises(RequestValidationError, match='dhis2_pass'):
            build_config_overrides({'dhis2_pass': 'secret'})

    @pytest.mark.parametrize('page_size', [0, -1, 5001, 'abc', True])
    def test_rejects_invalid_page_size(self, page_size):
        with pytest.raises(RequestValidationError, match='page_size'):
            build_config_overrides({'page_size': page_size})

    def test_rejects_config_with_extra_top_level_keys(self):
        with pytest.raises(RequestValidationError, match='only top-level key'):
            build_config_overrides({
                'config': {},
                'events_query_params': 'orgUnit=abc',
            })


class TestHttpEndpoints:
    @pytest.mark.parametrize('path', ['/', '/health', '/healthz'])
    def test_health_endpoint_returns_ok(self, http_server, path):
        status, body = request(http_server, 'GET', path)

        assert status == 200
        assert body == {'status': 'ok', 'service': 'event-custom-data-code'}

    def test_post_executes_mediator_and_returns_result(self, http_server):
        expected = {'events': [{'event': 'e1'}], 'metadata': {'replacedCount': 1}}
        with patch(
            'adapters.http_adapter.execute_mediator',
            return_value=(expected, 0, 200),
        ) as execute:
            status, body = request(
                http_server,
                'POST',
                '/event-custom-data-code',
                body={'config': {'events_query_params': 'orgUnit=abc'}},
            )

        assert status == 200
        assert body == expected
        execute.assert_called_once_with(
            {
                'events_query_params': 'orgUnit=abc',
                'sync_duplicate_mode': 'skip',
            },
            load_env=False,
        )

    @pytest.mark.parametrize('http_status', [400, 422, 502, 500])
    def test_post_propagates_core_error_status(self, http_server, http_status):
        with patch(
            'adapters.http_adapter.execute_mediator',
            return_value=({'error': 'core error'}, 1, http_status),
        ):
            status, body = request(http_server, 'POST', '/', body={})

        assert status == http_status
        assert body == {'error': 'core error'}

    def test_post_rejects_unknown_path(self, http_server):
        status, body = request(http_server, 'POST', '/unknown', body={})

        assert status == 404
        assert body == {'error': 'Not found'}

    def test_post_rejects_invalid_json(self, http_server):
        status, body = request(
            http_server,
            'POST',
            '/',
            raw_body=b'not-json',
        )

        assert status == 400
        assert body['error'] == 'Invalid request'

    def test_post_rejects_oversized_body(self):
        server = create_server(host='127.0.0.1', port=0, max_body_bytes=10)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()

        try:
            status, body = request(server, 'POST', '/', body={'too': 'large'})
        finally:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)

        assert status == 413
        assert body['error'] == 'Request too large'

    def test_unsupported_method_returns_405(self, http_server):
        status, body = request(http_server, 'DELETE', '/')

        assert status == 405
        assert body == {'error': 'Method not allowed'}


class TestExecuteMediatorResult:
    def test_missing_config_returns_400_and_does_not_print(self, capsys):
        from adapters.openhim_adapter import execute_mediator

        with patch('adapters.openhim_adapter.read_config', return_value={}), patch(
            'adapters.openhim_adapter.validate_config',
            return_value='EVENTS_QUERY_PARAMS is required',
        ):
            result, exit_code, status = execute_mediator({}, load_env=False)

        assert result == {
            'error': 'Missing configuration',
            'message': 'EVENTS_QUERY_PARAMS is required',
        }
        assert (exit_code, status) == (1, 400)
        assert capsys.readouterr().out == ''

    def test_mapping_error_returns_422(self):
        from adapters.openhim_adapter import MappingConfigurationError, execute_mediator

        with patch('adapters.openhim_adapter.read_config', return_value={}), patch(
            'adapters.openhim_adapter.validate_config',
            return_value=None,
        ), patch(
            'adapters.openhim_adapter.DHIS2Client.from_config',
            return_value=object(),
        ), patch(
            'adapters.openhim_adapter.resolve_attribute_map',
            side_effect=MappingConfigurationError('bad mapping'),
        ):
            result, exit_code, status = execute_mediator({}, load_env=False)

        assert result == {
            'error': 'Mapping configuration error',
            'message': 'bad mapping',
        }
        assert (exit_code, status) == (1, 422)

    def test_upstream_request_error_returns_502(self):
        import requests

        from adapters.openhim_adapter import execute_mediator

        with patch('adapters.openhim_adapter.read_config', return_value={}), patch(
            'adapters.openhim_adapter.validate_config',
            return_value=None,
        ), patch(
            'adapters.openhim_adapter.DHIS2Client.from_config',
            return_value=object(),
        ), patch(
            'adapters.openhim_adapter.resolve_attribute_map',
            side_effect=requests.exceptions.ConnectionError('DHIS2 down'),
        ):
            result, exit_code, status = execute_mediator({}, load_env=False)

        assert result['error'] == 'Upstream DHIS2 error'
        assert (exit_code, status) == (1, 502)


class TestVersionEndpoint:
    def test_version_endpoint_returns_info(self, http_server):
        with patch(
            'adapters.http_adapter.get_version_info',
            return_value={
                'git_sha': 'abc123def456',
                'build_date': '2026-12-10T00:00:00+00:00',
                'mapping_hashes': {'orgunit_mapping.csv': 'hash123'},
            },
        ):
            status, body = request(http_server, 'GET', '/version')

        assert status == 200
        assert body == {
            'git_sha': 'abc123def456',
            'build_date': '2026-12-10T00:00:00+00:00',
            'mapping_hashes': {'orgunit_mapping.csv': 'hash123'},
        }

    def test_version_endpoint_has_required_keys(self, http_server):
        status, body = request(http_server, 'GET', '/version')

        assert status == 200
        assert 'git_sha' in body
        assert 'build_date' in body
        assert 'mapping_hashes' in body
        assert isinstance(body['mapping_hashes'], dict)


class TestRunsEndpoint:
    def test_get_run_returns_404_for_nonexistent(self, http_server, tmp_path):
        db_path = str(tmp_path / "test.db")
        with patch(
            'adapters.http_adapter.create_sync_log_manager',
            return_value=type('M', (), {'db_path': db_path})(),
        ), patch(
            'adapters.http_adapter.get_run', return_value=None,
        ), patch(
            'adapters.http_adapter.sqlite3',
        ) as mock_sqlite:
            mock_conn = mock_sqlite.connect.return_value
            status, body = request(http_server, 'GET', '/runs/nonexistent-id')

        assert status == 404
        assert body == {'error': 'Run not found'}

    def test_get_run_returns_run_data_with_parsed_payload(self, http_server, tmp_path):
        db_path = str(tmp_path / "test.db")
        run_data = {
            'id': 'run-123',
            'status': 'completed',
            'fetched_count': 100,
            'transformed_count': 95,
            'sent_count': 90,
            'skipped_count': 5,
            'error_count': 0,
            'duration_ms': 1500,
            'result_payload': json.dumps({'fetched': 100, 'transformed': 95}),
        }
        with patch(
            'adapters.http_adapter.create_sync_log_manager',
            return_value=type('M', (), {'db_path': db_path})(),
        ), patch(
            'adapters.http_adapter.get_run', return_value=run_data,
        ), patch(
            'adapters.http_adapter.sqlite3',
        ):
            status, body = request(http_server, 'GET', '/runs/run-123')

        assert status == 200
        assert body['id'] == 'run-123'
        assert body['status'] == 'completed'
        assert body['result_payload'] == {'fetched': 100, 'transformed': 95}
