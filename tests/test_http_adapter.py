"""
Tests for the HTTP adapter used by OpenHIM channel routing.

The HTTP layer must validate requests strictly, expose a health endpoint, and
delegate execution to the existing mediator core without printing to stdout.
"""

import json
import threading
import uuid as uuid_mod
from http.client import HTTPConnection
from unittest.mock import patch

import pytest

from adapters.http_adapter import (
    RequestValidationError,
    build_config_overrides,
    create_server,
)
from core.pagination import encode_cursor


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


def request(server, method, path, body=None, raw_body=None, headers=None):
    host, port = server.server_address[:2]
    connection = HTTPConnection(host, port, timeout=3)

    payload = raw_body
    hdrs = {'Content-Type': 'application/json'}
    if headers:
        hdrs.update(headers)
    if body is not None:
        payload = json.dumps(body).encode('utf-8')

    try:
        connection.request(method, path, body=payload, headers=hdrs)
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
        call_args = execute.call_args
        overrides = call_args[0][0]
        assert overrides['events_query_params'] == 'orgUnit=abc'
        assert overrides['sync_duplicate_mode'] == 'skip'
        # correlation_id is auto-generated and added to overrides
        assert 'correlation_id' in overrides
        assert call_args[1] == {'load_env': False}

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


class TestPostPagingDeliveryCorrelation:
    def test_paging_applies_next_cursor_when_events_present(self, http_server):
        events = [{'event': f'e{i}'} for i in range(10)]
        expected = {
            'events': events,
            'metadata': {'replacedCount': 10},
        }
        with patch(
            'adapters.http_adapter.execute_mediator',
            return_value=(expected, 0, 200),
        ):
            status, body = request(
                http_server,
                'POST',
                '/event-custom-data-code',
                body={'config': {'page_size': '3'}},
            )

        assert status == 200
        assert len(body['events']) == 3
        assert [e['event'] for e in body['events']] == ['e0', 'e1', 'e2']
        assert body['metadata']['next_cursor'] is not None
        assert body['metadata']['page_size'] == 3
        assert body['metadata']['offset'] == 0
        assert body['metadata']['total'] == 10

    def test_paging_uses_cursor_from_query_string(self, http_server):
        events = [{'event': f'e{i}'} for i in range(10)]
        expected = {
            'events': events,
            'metadata': {'replacedCount': 10},
        }
        cursor = encode_cursor(2)
        with patch(
            'adapters.http_adapter.execute_mediator',
            return_value=(expected, 0, 200),
        ):
            status, body = request(
                http_server,
                'POST',
                f'/event-custom-data-code?cursor={cursor}',
                body={'config': {'page_size': '3'}},
            )

        assert status == 200
        assert body['metadata']['offset'] == 2
        assert len(body['events']) == 3
        assert [e['event'] for e in body['events']] == ['e2', 'e3', 'e4']

    def test_paging_no_next_cursor_when_all_events_fit(self, http_server):
        events = [{'event': f'e{i}'} for i in range(3)]
        expected = {
            'events': events,
            'metadata': {'replacedCount': 3},
        }
        with patch(
            'adapters.http_adapter.execute_mediator',
            return_value=(expected, 0, 200),
        ):
            status, body = request(
                http_server,
                'POST',
                '/event-custom-data-code',
                body={'config': {'page_size': '500'}},
            )

        assert status == 200
        assert len(body['events']) == 3
        assert body['metadata']['next_cursor'] is None
        assert body['metadata']['total'] == 3

    def test_paging_not_applied_when_no_events(self, http_server):
        expected = {
            'events': [],
            'metadata': {'replacedCount': 0},
        }
        with patch(
            'adapters.http_adapter.execute_mediator',
            return_value=(expected, 0, 200),
        ):
            status, body = request(
                http_server,
                'POST',
                '/event-custom-data-code',
                body={'config': {'page_size': '3'}},
            )

        assert status == 200
        assert body['events'] == []
        assert 'next_cursor' not in body['metadata']

    def test_dry_run_sets_deliver_false(self, http_server):
        with patch(
            'adapters.http_adapter.execute_mediator',
            return_value=({'events': [], 'metadata': {}}, 0, 200),
        ) as execute:
            request(
                http_server,
                'POST',
                '/event-custom-data-code?dry_run=true',
                body={'config': {'events_query_params': 'orgUnit=abc'}},
            )

        call_overrides = execute.call_args[0][0]
        assert call_overrides['deliver'] is False

    def test_dry_run_false_does_not_set_deliver(self, http_server):
        with patch(
            'adapters.http_adapter.execute_mediator',
            return_value=({'events': [], 'metadata': {}}, 0, 200),
        ) as execute:
            request(
                http_server,
                'POST',
                '/event-custom-data-code?dry_run=false',
                body={'config': {'events_query_params': 'orgUnit=abc'}},
            )

        call_overrides = execute.call_args[0][0]
        assert 'deliver' not in call_overrides

    def test_x_correlation_id_returned_when_provided(self, http_server):
        with patch(
            'adapters.http_adapter.execute_mediator',
            return_value=({'events': [], 'metadata': {}}, 0, 200),
        ):
            host, port = http_server.server_address[:2]
            connection = HTTPConnection(host, port, timeout=3)
            try:
                connection.request(
                    'POST',
                    '/event-custom-data-code',
                    body=b'{}',
                    headers={
                        'Content-Type': 'application/json',
                        'X-Correlation-ID': 'my-corr-id-123',
                    },
                )
                response = connection.getresponse()
                response.read()
                headers = dict(response.getheaders())
            finally:
                connection.close()

        assert headers.get('X-Correlation-ID') == 'my-corr-id-123'

    def test_x_correlation_id_generated_when_absent(self, http_server):
        with patch(
            'adapters.http_adapter.execute_mediator',
            return_value=({'events': [], 'metadata': {}}, 0, 200),
        ):
            host, port = http_server.server_address[:2]
            connection = HTTPConnection(host, port, timeout=3)
            try:
                connection.request(
                    'POST',
                    '/event-custom-data-code',
                    body=b'{}',
                    headers={'Content-Type': 'application/json'},
                )
                response = connection.getresponse()
                response.read()
                headers = dict(response.getheaders())
            finally:
                connection.close()

        cid = headers.get('X-Correlation-ID')
        assert cid is not None
        uuid_mod.UUID(cid)  # must be a valid UUID


class TestAdminEndpoints:
    def test_admin_get_mapping_unauthorized_without_token(self, http_server):
        with patch(
            'adapters.http_adapter.validate_bearer_token', return_value=False,
        ):
            status, body = request(http_server, 'GET', '/admin/mappings/orgunit')

        assert status == 401
        assert body['error'] == 'Unauthorized'

    def test_admin_get_mapping_unauthorized_with_bad_token(self, http_server):
        with patch(
            'adapters.http_adapter.validate_bearer_token', return_value=False,
        ):
            status, body = request(
                http_server,
                'GET',
                '/admin/mappings/orgunit',
                headers={'Authorization': 'Bearer wrong-token'},
            )

        assert status == 401

    def test_admin_get_mapping_returns_404_when_no_active_version(self, http_server):
        with patch(
            'adapters.http_adapter.validate_bearer_token', return_value=True,
        ), patch(
            'adapters.http_adapter.get_active_version', return_value=None,
        ), patch(
            'adapters.http_adapter.create_sync_log_manager',
            return_value=type('M', (), {'db_path': 'sync_log.db'})(),
        ):
            status, body = request(
                http_server,
                'GET',
                '/admin/mappings/orgunit',
                headers={'Authorization': 'Bearer test-token'},
            )

        assert status == 404
        assert body['error'] == 'No active mapping version'

    def test_admin_get_mapping_returns_active_version(self, http_server):
        version = {
            'version_id': 'orgunit_20261210_120000_abc123',
            'mapping_type': 'orgunit',
            'filename': 'orgunit_mapping.csv',
            'sha256': 'abc123def',
            'created_at': '2026-12-10T12:00:00+00:00',
            'created_by': 'admin',
            'is_active': 1,
        }
        with patch(
            'adapters.http_adapter.validate_bearer_token', return_value=True,
        ), patch(
            'adapters.http_adapter.get_active_version', return_value=version,
        ), patch(
            'adapters.http_adapter.create_sync_log_manager',
            return_value=type('M', (), {'db_path': 'sync_log.db'})(),
        ):
            status, body = request(
                http_server,
                'GET',
                '/admin/mappings/orgunit',
                headers={'Authorization': 'Bearer test-token'},
            )

        assert status == 200
        assert body == version

    def test_admin_get_mapping_rejects_unknown_type(self, http_server):
        with patch(
            'adapters.http_adapter.validate_bearer_token', return_value=True,
        ):
            status, body = request(
                http_server,
                'GET',
                '/admin/mappings/unknown_type',
                headers={'Authorization': 'Bearer test-token'},
            )

        assert status == 400
        assert body['error'] == 'Unknown mapping type'

    def test_admin_put_mapping_unauthorized(self, http_server):
        with patch(
            'adapters.http_adapter.validate_bearer_token', return_value=False,
        ):
            status, body = request(
                http_server,
                'PUT',
                '/admin/mappings/orgunit',
                body={'content': 'orgunit_uid,custom_code\nUID,CODE\n'},
            )

        assert status == 401

    def test_admin_put_mapping_creates_new_version(self, http_server):
        with patch(
            'adapters.http_adapter.validate_bearer_token', return_value=True,
        ), patch(
            'adapters.http_adapter.upload_mapping',
            return_value='orgunit_20261210_120000_def456',
        ) as upload, patch(
            'adapters.http_adapter.write_audit',
        ) as audit, patch(
            'adapters.http_adapter.create_sync_log_manager',
            return_value=type('M', (), {'db_path': 'sync_log.db'})(),
        ):
            status, body = request(
                http_server,
                'PUT',
                '/admin/mappings/orgunit',
                body={'content': 'orgunit_uid,custom_code\nUID,CODE\n'},
                headers={'Authorization': 'Bearer test-token'},
            )

        assert status == 200
        assert body['version_id'] == 'orgunit_20261210_120000_def456'
        upload.assert_called_once()
        audit.assert_called_once()

    def test_admin_put_mapping_rejects_invalid_content(self, http_server):
        from core.mapping_store import MappingStoreError

        with patch(
            'adapters.http_adapter.validate_bearer_token', return_value=True,
        ), patch(
            'adapters.http_adapter.upload_mapping',
            side_effect=MappingStoreError('invalid content'),
        ):
            status, body = request(
                http_server,
                'PUT',
                '/admin/mappings/orgunit',
                body={'content': 'bad\n'},
                headers={'Authorization': 'Bearer test-token'},
            )

        assert status == 400
        assert body['error'] == 'Invalid mapping'

    def test_admin_put_mapping_missing_content(self, http_server):
        with patch(
            'adapters.http_adapter.validate_bearer_token', return_value=True,
        ):
            status, body = request(
                http_server,
                'PUT',
                '/admin/mappings/orgunit',
                body={},
                headers={'Authorization': 'Bearer test-token'},
            )

        assert status == 400
        assert body['error'] == 'Invalid mapping'

    def test_admin_reload_unauthorized(self, http_server):
        with patch(
            'adapters.http_adapter.validate_bearer_token', return_value=False,
        ):
            status, body = request(http_server, 'POST', '/admin/reload')

        assert status == 401

    def test_admin_reload_ok(self, http_server):
        with patch(
            'adapters.http_adapter.validate_bearer_token', return_value=True,
        ), patch(
            'adapters.http_adapter.write_audit',
        ) as audit:
            status, body = request(
                http_server,
                'POST',
                '/admin/reload',
                headers={'Authorization': 'Bearer test-token'},
            )

        assert status == 200
        assert body['status'] == 'reloaded'
        audit.assert_called_once()

    def test_admin_unknown_path_returns_404(self, http_server):
        with patch(
            'adapters.http_adapter.validate_bearer_token', return_value=True,
        ):
            status, body = request(
                http_server,
                'GET',
                '/admin/unknown',
                headers={'Authorization': 'Bearer test-token'},
            )

        assert status == 404


def request_raw(server, method, path, headers=None):
    """Make a raw HTTP request and return (status, content_type, body_text)."""
    host, port = server.server_address[:2]
    connection = HTTPConnection(host, port, timeout=3)
    hdrs = {}
    if headers:
        hdrs.update(headers)
    try:
        connection.request(method, path, headers=hdrs)
        response = connection.getresponse()
        body = response.read().decode('utf-8')
        return response.status, response.getheader('Content-Type', ''), body
    finally:
        connection.close()


class TestMetricsEndpoint:
    def test_metrics_endpoint_returns_prometheus_text_format(self, http_server):
        status, content_type, body = request_raw(http_server, 'GET', '/metrics')

        assert status == 200
        assert 'text/plain' in content_type
        assert 'mediator_up 1' in body
        assert 'mediator_uptime_seconds' in body
        assert 'sync_events_fetched_total' in body
        assert 'sync_events_transformed_total' in body
        assert 'sync_events_sent_total' in body
        assert 'sync_events_skipped_total' in body
        assert 'sync_events_errors_total' in body
        assert 'db_size_bytes' in body

    def test_metrics_endpoint_reflects_db_runs(self, http_server, tmp_path):
        db_path = str(tmp_path / 'test_sync.db')
        import sqlite3

        conn = sqlite3.connect(db_path)
        conn.execute(
            """
            CREATE TABLE runs (
                id TEXT PRIMARY KEY,
                status TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                completed_at TIMESTAMP,
                fetched_count INTEGER DEFAULT 0,
                transformed_count INTEGER DEFAULT 0,
                sent_count INTEGER DEFAULT 0,
                skipped_count INTEGER DEFAULT 0,
                error_count INTEGER DEFAULT 0,
                duration_ms INTEGER,
                mapping_version TEXT,
                result_payload TEXT,
                correlation_id TEXT
            )
            """
        )
        conn.execute(
            """
            INSERT INTO runs
            (id, status, completed_at, fetched_count, transformed_count,
             sent_count, skipped_count, error_count, duration_ms)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                'run-1', 'completed', '2026-12-10T10:00:00+00:00',
                100, 95, 90, 5, 0, 1500,
            ),
        )
        conn.execute(
            """
            INSERT INTO runs
            (id, status, completed_at, fetched_count, transformed_count,
             sent_count, skipped_count, error_count, duration_ms)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                'run-2', 'failed', None, 50, 45, 40, 5, 5, 800,
            ),
        )
        conn.commit()
        conn.close()

        with patch(
            'adapters.http_adapter.create_sync_log_manager',
            return_value=type('M', (), {'db_path': db_path})(),
        ):
            status, content_type, body = request_raw(http_server, 'GET', '/metrics')

        assert status == 200
        assert 'sync_runs_total{status="completed"} 1' in body
        assert 'sync_runs_total{status="failed"} 1' in body
        assert 'sync_events_fetched_total 100' in body
        assert 'sync_events_errors_total 0' in body
        assert 'sync_last_run_timestamp' in body
        assert 'sync_duration_seconds 1.5' in body

    def test_metrics_endpoint_500_when_db_path_invalid(self, http_server, tmp_path):
        db_path = str(tmp_path / 'nonexistent_dir' / 'sync_log.db')
        with patch(
            'adapters.http_adapter.create_sync_log_manager',
            return_value=type('M', (), {'db_path': db_path})(),
        ):
            status, content_type, body = request_raw(http_server, 'GET', '/metrics')

        assert status == 500
