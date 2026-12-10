"""
HTTP adapter for the event-custom-data-code mediator.

OpenHIM routes channel requests to an HTTP endpoint. This adapter exposes the
existing mediator core as a long-running HTTP service so OpenHIM can call
POST /event-custom-data-code instead of relying on a one-shot stdin/stdout
process.

The HTTP request may override only query and transformation settings. Credentials,
URLs, mapping paths, and the sync database path remain server-controlled.
"""

import json
import logging
import os
import sqlite3
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Optional, Tuple
from urllib.parse import urlparse, parse_qs

from adapters.openhim_adapter import execute_mediator
from core.admin_auth import validate_bearer_token
from core.audit import write_audit
from core.config import load_dotenv, read_config
from core.mapping_store import (
    MappingStoreError,
    get_active_version,
    upload_mapping,
    validate_mapping_content,
)
from core.pagination import paginate
from core.run_model import get_run
from core.sync_log import create_sync_log_manager
from core.version import get_version_info

logger = logging.getLogger(__name__)

DEFAULT_HOST = '0.0.0.0'
DEFAULT_PORT = 3005
DEFAULT_MAX_BODY_BYTES = 1024 * 1024
MAX_QUERY_LENGTH = 8192
MAX_PAGE_SIZE = 5000
DEFAULT_HTTP_DUPLICATE_MODE = 'skip'

BOOL_CONFIG_KEYS = frozenset({
    'transform_cec',
    'transform_dataelements',
    'transform_options',
    'validate_input',
    'validate_output',
    'validation_strict',
    'deliver',
})
STRING_CONFIG_KEYS = frozenset({
    'events_query_params',
    'event_query_default',
    'program_stages',
    'validation_rules_path',
    'mapping_db_url',
    'mapping_db_query_orgunit',
    'mapping_db_query_dataelement',
    'mapping_db_query_option',
    'mapping_db_uid_col',
    'mapping_db_code_col',
    'correlation_id',
})
ALLOWED_CONFIG_KEYS = frozenset({
    *BOOL_CONFIG_KEYS,
    *STRING_CONFIG_KEYS,
    'page_size',
    'sync_duplicate_mode',
})
CONFIG_KEY_ALIASES = {
    'EVENTS_QUERY_PARAMS': 'events_query_params',
    'EVENT_QUERY_DEFAULT': 'event_query_default',
    'PAGE_SIZE': 'page_size',
    'TRANSFORM_CEC': 'transform_cec',
    'TRANSFORM_DATAELEMENTS': 'transform_dataelements',
    'TRANSFORM_OPTIONS': 'transform_options',
    'SYNC_DUPLICATE_MODE': 'sync_duplicate_mode',
    'PROGRAM_STAGES': 'program_stages',
    'VALIDATE_INPUT': 'validate_input',
    'VALIDATE_OUTPUT': 'validate_output',
    'VALIDATION_STRICT': 'validation_strict',
    'VALIDATION_RULES_PATH': 'validation_rules_path',
    'MAPPING_DB_URL': 'mapping_db_url',
    'MAPPING_DB_QUERY_ORGUNIT': 'mapping_db_query_orgunit',
    'MAPPING_DB_QUERY_DATAELEMENT': 'mapping_db_query_dataelement',
    'MAPPING_DB_QUERY_OPTION': 'mapping_db_query_option',
    'MAPPING_DB_UID_COL': 'mapping_db_uid_col',
    'MAPPING_DB_CODE_COL': 'mapping_db_code_col',
    'X_CORRELATION_ID': 'correlation_id',
}
ALLOWED_DUPLICATE_MODES = frozenset({'skip', 'update', 'force'})
ALLOWED_POST_PATHS = frozenset({'/', '/event-custom-data-code'})
ADMIN_PATH_PREFIX = '/admin/'
ADMIN_RELOAD_PATH = '/admin/reload'
MAPPING_TYPES = frozenset({'orgunit', 'dataelement', 'option'})
MAPPINGS_DIR = 'mappings'


class RequestValidationError(ValueError):
    """Raised when an HTTP request payload is not valid for the mediator."""


class RequestTooLarge(RequestValidationError):
    """Raised when an HTTP request body exceeds the configured limit."""


def _coerce_bool(key: str, value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        normalized = value.strip().lower()
        if normalized == 'true':
            return True
        if normalized == 'false':
            return False
    raise RequestValidationError(f"'{key}' must be a boolean or 'true'/'false'")


def _coerce_page_size(value: Any) -> str:
    if isinstance(value, bool):
        raise RequestValidationError("'page_size' must be a positive integer")

    try:
        page_size = int(value)
    except (TypeError, ValueError):
        raise RequestValidationError("'page_size' must be a positive integer") from None

    if page_size < 1 or page_size > MAX_PAGE_SIZE:
        raise RequestValidationError(
            f"'page_size' must be between 1 and {MAX_PAGE_SIZE}"
        )
    return str(page_size)


def _validate_query(value: Any, key: str) -> str:
    if not isinstance(value, str):
        raise RequestValidationError(f"'{key}' must be a string")
    if len(value) > MAX_QUERY_LENGTH:
        raise RequestValidationError(
            f"'{key}' must be at most {MAX_QUERY_LENGTH} characters"
        )
    return value


def build_config_overrides(payload: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    """
    Validate an HTTP request body and return safe mediator config overrides.

    Accepted body forms:
      {}
      {"config": {...}}
      {...same safe keys...}

    The duplicate mode defaults to 'skip' over HTTP because prompt mode would
    block a request waiting for terminal input.
    """
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        raise RequestValidationError('Request body must be a JSON object')

    if 'config' in payload:
        if set(payload) != {'config'}:
            raise RequestValidationError(
                "When 'config' is present it must be the only top-level key"
            )
        config = payload['config']
    else:
        config = payload

    if not isinstance(config, dict):
        raise RequestValidationError("'config' must be a JSON object")

    normalized_config: Dict[str, Any] = {}
    for key, value in config.items():
        normalized_key = CONFIG_KEY_ALIASES.get(key, key)
        if normalized_key in normalized_config:
            raise RequestValidationError(
                f"Config key '{normalized_key}' was provided more than once"
            )
        normalized_config[normalized_key] = value

    unknown_keys = sorted(set(normalized_config) - ALLOWED_CONFIG_KEYS)
    if unknown_keys:
        allowed = ', '.join(sorted(ALLOWED_CONFIG_KEYS))
        raise RequestValidationError(
            f"Unsupported config key(s): {', '.join(unknown_keys)}. "
            f"Allowed keys: {allowed}"
        )

    overrides: Dict[str, Any] = {}
    for key, value in normalized_config.items():
        if key in BOOL_CONFIG_KEYS:
            overrides[key] = _coerce_bool(key, value)
        elif key in STRING_CONFIG_KEYS:
            if key == 'program_stages':
                # Parse comma-separated program stages into a list
                if isinstance(value, str):
                    overrides[key] = [s.strip() for s in value.split(',') if s.strip()]
                elif isinstance(value, list):
                    overrides[key] = [str(s).strip() for s in value if str(s).strip()]
                else:
                    raise RequestValidationError("'program_stages' must be a comma-separated string or a list")
            else:
                overrides[key] = _validate_query(value, key)
        elif key == 'page_size':
            overrides[key] = _coerce_page_size(value)
        elif key == 'sync_duplicate_mode':
            if not isinstance(value, str):
                raise RequestValidationError("'sync_duplicate_mode' must be a string")
            mode = value.strip().lower()
            if mode == 'prompt':
                raise RequestValidationError(
                    "'sync_duplicate_mode=prompt' is not supported over HTTP"
                )
            if mode not in ALLOWED_DUPLICATE_MODES:
                raise RequestValidationError(
                    f"'sync_duplicate_mode' must be one of: "
                    f"{', '.join(sorted(ALLOWED_DUPLICATE_MODES))}"
                )
            overrides[key] = mode

    overrides.setdefault('sync_duplicate_mode', DEFAULT_HTTP_DUPLICATE_MODE)
    return overrides


class MediatorHTTPRequestHandler(BaseHTTPRequestHandler):
    """HTTP/1.1 request handler for the mediator endpoint and health check."""

    protocol_version = 'HTTP/1.1'
    server_version = 'event-custom-data-code/1.0'

    def version_string(self) -> str:
        return self.server_version

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path in ('/', '/health', '/healthz'):
            self._send_json(200, {
                'status': 'ok',
                'service': 'event-custom-data-code',
            })
        elif path == '/version':
            self._send_json(200, get_version_info())
        elif path.startswith('/runs/'):
            self._handle_get_run(path)
        elif path.startswith(ADMIN_PATH_PREFIX):
            self._handle_admin_get(path)
        else:
            self._send_json(404, {'error': 'Not found'})

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        if path == ADMIN_RELOAD_PATH:
            self._handle_admin_reload()
            return
        if path not in ALLOWED_POST_PATHS:
            self._send_json(404, {'error': 'Not found'})
            return

        try:
            payload = self._read_json_body()
            overrides = build_config_overrides(payload)

            # Correlation ID from X-Correlation-ID header (generate if absent)
            correlation_id = self.headers.get('X-Correlation-ID', '').strip()
            if not correlation_id:
                correlation_id = str(uuid.uuid4())
            overrides['correlation_id'] = correlation_id

            # dry_run=true query param -> deliver=false (transform only, no delivery)
            query = parse_qs(parsed.query)
            if query.get('dry_run', [''])[0].lower() == 'true':
                overrides['deliver'] = False

            # Cursor for paging (query string or body)
            cursor = query.get('cursor', [None])[0]
            if cursor is None and isinstance(payload, dict):
                cursor = payload.get('cursor')

            with self.server.request_lock:
                result, _exit_code, http_status = execute_mediator(
                    overrides,
                    load_env=False,
                )

            # Apply cursor paging to events (only when events are present)
            events = result.get('events', [])
            if isinstance(events, list) and events:
                page_size = int(overrides.get('page_size', '500'))
                paged = paginate(events, page_size=page_size, cursor=cursor)
                result['events'] = paged['items']
                result['metadata']['next_cursor'] = paged['next_cursor']
                result['metadata']['page_size'] = paged['page_size']
                result['metadata']['offset'] = paged['offset']
                result['metadata']['total'] = paged['total']

            self._send_json(
                http_status,
                result,
                extra_headers={'X-Correlation-ID': correlation_id},
            )
        except RequestTooLarge as e:
            self._send_json(413, {'error': 'Request too large', 'message': str(e)})
        except RequestValidationError as e:
            self._send_json(400, {'error': 'Invalid request', 'message': str(e)})
        except Exception:
            logger.exception('Unexpected HTTP adapter error')
            self._send_json(500, {
                'error': 'Internal error',
                'message': 'Unexpected HTTP adapter error',
            })

    def do_PUT(self) -> None:
        path = urlparse(self.path).path
        if path.startswith(ADMIN_PATH_PREFIX):
            self._handle_admin_put(path)
        else:
            self._method_not_allowed()

    def do_PATCH(self) -> None:
        self._method_not_allowed()

    def do_DELETE(self) -> None:
        self._method_not_allowed()

    def _handle_get_run(self, path: str) -> None:
        run_id = path[len('/runs/'):]
        if not run_id or '/' in run_id:
            self._send_json(404, {'error': 'Not found'})
            return

        load_dotenv()
        config = read_config({})
        manager = create_sync_log_manager(config)
        conn = sqlite3.connect(manager.db_path)
        try:
            run = get_run(conn, run_id)
        finally:
            conn.close()

        if run is None:
            self._send_json(404, {'error': 'Run not found'})
            return

        if run.get('result_payload'):
            try:
                run['result_payload'] = json.loads(run['result_payload'])
            except (json.JSONDecodeError, TypeError):
                pass

        self._send_json(200, run)

    def _check_admin_auth(self) -> bool:
        """Return True when the request carries a valid admin bearer token.

        Sends a 401 and returns False otherwise.
        """
        auth_header = self.headers.get('Authorization')
        if not validate_bearer_token(auth_header):
            self._send_json(
                401,
                {'error': 'Unauthorized', 'message': 'Admin bearer token required'},
                extra_headers={'WWW-Authenticate': 'Bearer'},
            )
            return False
        return True

    def _get_db_path(self) -> str:
        load_dotenv()
        config = read_config({})
        manager = create_sync_log_manager(config)
        return manager.db_path

    def _handle_admin_get(self, path: str) -> None:
        if not self._check_admin_auth():
            return

        parts = path[len(ADMIN_PATH_PREFIX):].split('/')
        if len(parts) != 2 or parts[0] != 'mappings':
            self._send_json(404, {'error': 'Not found'})
            return

        mapping_type = parts[1]
        if mapping_type not in MAPPING_TYPES:
            self._send_json(400, {'error': 'Unknown mapping type'})
            return

        db_path = self._get_db_path()
        version = get_active_version(db_path, mapping_type)
        if version is None:
            self._send_json(404, {'error': 'No active mapping version'})
            return

        self._send_json(200, version)

    def _handle_admin_put(self, path: str) -> None:
        if not self._check_admin_auth():
            return

        parts = path[len(ADMIN_PATH_PREFIX):].split('/')
        if len(parts) != 2 or parts[0] != 'mappings':
            self._send_json(404, {'error': 'Not found'})
            return

        mapping_type = parts[1]
        if mapping_type not in MAPPING_TYPES:
            self._send_json(400, {'error': 'Unknown mapping type'})
            return

        try:
            payload = self._read_json_body()
        except RequestValidationError as e:
            self._send_json(400, {'error': 'Invalid request', 'message': str(e)})
            return

        content = payload.get('content') if isinstance(payload, dict) else None
        if not isinstance(content, str) or not content.strip():
            self._send_json(
                400,
                {'error': 'Invalid mapping', 'message': 'content is required'},
            )
            return

        errors = validate_mapping_content(mapping_type, content)
        if errors:
            self._send_json(
                400,
                {'error': 'Invalid mapping', 'message': '; '.join(errors)},
            )
            return

        db_path = self._get_db_path()
        try:
            version_id = upload_mapping(
                db_path,
                MAPPINGS_DIR,
                mapping_type,
                f'{mapping_type}_mapping.csv',
                content,
                'admin',
            )
        except MappingStoreError as e:
            self._send_json(400, {'error': 'Invalid mapping', 'message': str(e)})
            return

        correlation_id = self.headers.get('X-Correlation-ID', '').strip() or str(uuid.uuid4())
        try:
            write_audit(
                db_path,
                'mapping_upload',
                'admin',
                f'{mapping_type}_mapping.csv',
                {'version_id': version_id, 'filename': f'{mapping_type}_mapping.csv'},
                correlation_id,
            )
        except Exception:
            logger.exception('Failed to write audit entry for mapping upload')

        self._send_json(
            200,
            {'version_id': version_id, 'mapping_type': mapping_type},
            extra_headers={'X-Correlation-ID': correlation_id},
        )

    def _handle_admin_reload(self) -> None:
        if not self._check_admin_auth():
            return

        db_path = self._get_db_path()
        correlation_id = self.headers.get('X-Correlation-ID', '').strip() or str(uuid.uuid4())
        try:
            write_audit(
                db_path,
                'reload',
                'admin',
                'config',
                {'reason': 'admin_reload'},
                correlation_id,
            )
        except Exception:
            logger.exception('Failed to write audit entry for reload')

        self._send_json(
            200,
            {'status': 'reloaded'},
            extra_headers={'X-Correlation-ID': correlation_id},
        )

    def _method_not_allowed(self) -> None:
        self._send_json(
            405,
            {'error': 'Method not allowed'},
            extra_headers={'Allow': 'GET, POST'},
        )

    def _read_json_body(self) -> Dict[str, Any]:
        content_length = self.headers.get('Content-Length')
        if content_length is None:
            raise RequestValidationError('Content-Length header is required')

        try:
            length = int(content_length)
        except ValueError:
            raise RequestValidationError('Content-Length must be an integer') from None

        if length < 0:
            raise RequestValidationError('Content-Length must not be negative')
        if length == 0:
            return {}
        if length > self.server.max_body_bytes:
            raise RequestTooLarge(
                f'Request body exceeds {self.server.max_body_bytes} bytes'
            )

        raw = self.rfile.read(length)
        if not raw.strip():
            return {}

        try:
            payload = json.loads(raw.decode('utf-8'))
        except UnicodeDecodeError:
            raise RequestValidationError('Request body must be UTF-8 encoded') from None
        except json.JSONDecodeError as e:
            raise RequestValidationError(f'Request body is not valid JSON: {e}') from None

        return payload

    def _send_json(
        self,
        status: int,
        payload: Dict[str, Any],
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode('utf-8')
        self.close_connection = True
        self.send_response(status)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Connection', 'close')
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt: str, *args: Any) -> None:
        logger.info('%s - %s', self.address_string(), fmt % args)


class MediatorHTTPServer(ThreadingHTTPServer):
    """Threaded HTTP server carrying the request-body limit."""

    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: Tuple[str, int],
        RequestHandlerClass: type[BaseHTTPRequestHandler],
        max_body_bytes: int = DEFAULT_MAX_BODY_BYTES,
    ) -> None:
        self.max_body_bytes = max_body_bytes
        self.request_lock = threading.Lock()
        super().__init__(server_address, RequestHandlerClass)


def create_server(
    host: Optional[str] = None,
    port: Optional[int] = None,
    max_body_bytes: Optional[int] = None,
) -> MediatorHTTPServer:
    """Create the HTTP server without starting it."""
    resolved_host = host if host is not None else os.getenv('HTTP_HOST', DEFAULT_HOST)
    resolved_port = int(
        port if port is not None else os.getenv('HTTP_PORT', str(DEFAULT_PORT))
    )
    resolved_max_body = int(
        max_body_bytes
        if max_body_bytes is not None
        else os.getenv('HTTP_MAX_BODY_BYTES', str(DEFAULT_MAX_BODY_BYTES))
    )

    return MediatorHTTPServer(
        (resolved_host, resolved_port),
        MediatorHTTPRequestHandler,
        max_body_bytes=resolved_max_body,
    )


def run_http_server(
    host: Optional[str] = None,
    port: Optional[int] = None,
) -> int:
    """Run the HTTP mediator until interrupted."""
    load_dotenv()
    server = create_server(host, port)
    bound_host, bound_port = server.server_address[:2]
    logger.info('HTTP mediator listening on %s:%s', bound_host, bound_port)

    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info('HTTP mediator stopping')
    finally:
        server.server_close()

    return 0
