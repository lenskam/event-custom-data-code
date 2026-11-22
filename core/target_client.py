"""
Target System Client - Optional utility for sending events to SIGEC BUNEC.

This is a standalone utility that can be used:
1. As a separate OpenHIM mediator that receives events via OpenHIM channel
2. For manual POST operations
3. For testing target system connectivity

The main event-orgunit-custom-code mediator does NOT use this directly.
Instead, OpenHIM routes transformed events to the target system via TARGET_SYSTEM_CHANNEL.

Authentication methods supported (same as DHIS2Client):
- Basic Auth (username/password)
- API Key via header (Bearer token or custom header like X-API-Key)

Security features:
- SSRF protection: validates target URL against private IP ranges
- TLS verification: enabled by default, explicit opt-in required to disable
- Sanitized logging: URLs logged without credentials
"""

import logging
import ipaddress
import socket
from typing import Dict, Any, List, Optional
from urllib.parse import urlparse, urlunparse

import requests

logger = logging.getLogger(__name__)


# Private IP ranges to block for SSRF protection
_PRIVATE_IP_NETWORKS = [
    ipaddress.ip_network('127.0.0.0/8'),      # Loopback
    ipaddress.ip_network('::1/128'),           # IPv6 loopback
    ipaddress.ip_network('169.254.0.0/16'),    # Link-local
    ipaddress.ip_network('10.0.0.0/8'),        # RFC1918 private
    ipaddress.ip_network('172.16.0.0/12'),     # RFC1918 private
    ipaddress.ip_network('192.168.0.0/16'),    # RFC1918 private
    ipaddress.ip_network('fc00::/7'),          # IPv6 ULA
    ipaddress.ip_network('fe80::/10'),         # IPv6 link-local
]


def _sanitize_url(url: str) -> str:
    """
    Sanitize URL for safe logging by removing userinfo component.

    Args:
        url: Full URL that may contain credentials

    Returns:
        Sanitized URL with only scheme, hostname, port, and path
    """
    try:
        parsed = urlparse(url)
        # Reconstruct netloc without userinfo
        netloc = parsed.netloc
        if '@' in netloc:
            netloc = netloc.split('@')[-1]
        safe_parsed = parsed._replace(netloc=netloc)
        return urlunparse(safe_parsed)
    except Exception:
        return url


def _resolve_hostname_ips(hostname: str) -> List[str]:
    """
    Resolve hostname to all IP addresses (A and AAAA records).

    Args:
        hostname: Hostname to resolve

    Returns:
        List of IP address strings
    """
    ips = []
    try:
        # Get all address info for the hostname
        infos = socket.getaddrinfo(hostname, None, socket.AF_UNSPEC, socket.SOCK_STREAM)
        for info in infos:
            ip = info[4][0]  # (family, type, proto, canonname, sockaddr)
            if ip not in ips:
                ips.append(ip)
    except socket.gaierror as e:
        logger.warning(f"Failed to resolve hostname '{hostname}': {e}")
    return ips


def _is_private_ip(ip_str: str) -> bool:
    """
    Check if an IP address is in a private/reserved range.

    Args:
        ip_str: IP address string

    Returns:
        True if IP is private, False otherwise
    """
    try:
        ip = ipaddress.ip_address(ip_str)
        for network in _PRIVATE_IP_NETWORKS:
            if ip in network:
                return True
    except ValueError:
        pass
    return False


def _validate_target_url(url: str, allow_private: bool = False) -> tuple[bool, str]:
    """
    Validate target URL to prevent SSRF attacks.

    Checks:
    1. URL uses HTTP/HTTPS scheme
    2. Hostname resolves to non-private IPs (unless allow_private=True)
    3. No userinfo in URL (credentials should be in headers)

    Args:
        url: Target URL to validate
        allow_private: If True, allow private IPs (for testing only)

    Returns:
        Tuple of (is_valid, error_message)
    """
    if not url:
        return False, "URL is empty"

    try:
        parsed = urlparse(url)

        # Check scheme
        if parsed.scheme not in ('http', 'https'):
            return False, f"Invalid scheme: {parsed.scheme}. Only http/https allowed"

        # Check for userinfo (credentials in URL)
        if parsed.username or parsed.password:
            return False, "URL contains credentials. Use headers for authentication instead"

        hostname = parsed.hostname
        if not hostname:
            return False, "URL missing hostname"

        # Resolve hostname to IPs
        ips = _resolve_hostname_ips(hostname)
        if not ips:
            return False, f"Could not resolve hostname: {hostname}"

        # Check each resolved IP against private ranges
        if not allow_private:
            private_ips = [ip for ip in ips if _is_private_ip(ip)]
            if private_ips:
                return False, f"SSRF protection: hostname '{hostname}' resolves to private IPs: {private_ips}"

        return True, ""

    except Exception as e:
        return False, f"URL validation failed: {e}"


class TargetSystemClient:
    """Client for sending events to the target system (SIGEC BUNEC).

    Supports multiple authentication methods:
    - Basic Auth (target_system_user + target_system_pass)
    - API Key via Authorization header (target_system_api_key as Bearer)
    - API Key via custom header (target_system_api_key + target_system_api_key_header)

    Security:
    - SSRF protection: validates target URL against private IP ranges
    - TLS verification: enabled by default, explicit opt-in required to disable
    - Sanitized logging: URLs logged without credentials
    """

    def __init__(self, config: Dict[str, Any]):
        """
        Initialize target system client.

        Args:
            config: Configuration dictionary with keys:
                - target_system_url: Base URL of target system API (required)
                - target_system_user: Username for Basic Auth (optional)
                - target_system_pass: Password for Basic Auth (optional)
                - target_system_api_key: API key for header auth (optional)
                - target_system_api_key_header: Custom header name for API key (default: 'Authorization')
                - target_system_timeout: Request timeout in seconds (default: 30)
                - target_system_verify_ssl: Whether to verify SSL certificates (default: True)
                - target_system_allow_insecure_ssl: Explicit opt-in to disable SSL verification (default: False)
                - target_system_allow_private_ips: Allow private IPs for testing (default: False)
        """
        self.base_url = config.get('target_system_url', '').rstrip('/')
        self.timeout = config.get('target_system_timeout', 30)
        self.verify_ssl = config.get('target_system_verify_ssl', True)
        self.allow_insecure_ssl = config.get('target_system_allow_insecure_ssl', False)
        self.allow_private_ips = config.get('target_system_allow_private_ips', False)

        if not self.base_url:
            raise ValueError("target_system_url is required for TargetSystemClient")

        # Validate URL to prevent SSRF
        is_valid, error = _validate_target_url(self.base_url, allow_private=self.allow_private_ips)
        if not is_valid:
            raise ValueError(f"Invalid target_system_url: {error}")

        # Handle SSL verification with explicit warning
        effective_verify = self.verify_ssl and not self.allow_insecure_ssl
        if not effective_verify:
            logger.warning(
                "SECURITY WARNING: SSL certificate verification is DISABLED for target system. "
                "This exposes connections to man-in-the-middle attacks. "
                "Set target_system_allow_insecure_ssl=false and use proper certificates in production."
            )
        self.session = requests.Session()
        self.session.headers.update({
            'Content-Type': 'application/json',
            'Accept': 'application/json'
        })
        self.session.verify = effective_verify

        # Disable redirects to prevent SSRF via redirect
        self.session.max_redirects = 0

        # Set authentication: API Key takes priority over Basic Auth
        api_key = config.get('target_system_api_key', '')
        api_key_header = config.get('target_system_api_key_header', 'Authorization')
        username = config.get('target_system_user', '')
        password = config.get('target_system_pass', '')

        if api_key:
            if api_key_header.lower() == 'authorization':
                self.session.headers['Authorization'] = f'Bearer {api_key}'
                logger.debug("Using API Key (Bearer token) authentication")
            else:
                self.session.headers[api_key_header] = api_key
                logger.debug(f"Using API Key via custom header: {api_key_header}")
        elif username and password:
            self.session.auth = (username, password)
            logger.debug("Using Basic Auth authentication")
        else:
            logger.warning("No target system credentials provided - requests may fail")

    def _build_url(self, endpoint: str) -> str:
        """Build full URL with sanitized logging."""
        url = f"{self.base_url}{endpoint}"
        return url

    def _log_request(self, method: str, endpoint: str, event_uid: str = None):
        """Log request with sanitized URL."""
        url = self._build_url(endpoint)
        safe_url = _sanitize_url(url)
        if event_uid:
            logger.debug(f"{method} event {event_uid} to {safe_url}")
        else:
            logger.debug(f"{method} {safe_url}")

    def send_event(self, event: Dict[str, Any]) -> requests.Response:
        """
        Send a single event to the target system.

        Args:
            event: Transformed event payload

        Returns:
            Response object from the target system
        """
        endpoint = "/api/events"
        self._log_request("POST", endpoint, event.get('event'))
        url = self._build_url(endpoint)
        return self.session.post(url, json=event, timeout=self.timeout, allow_redirects=False)

    def send_batch(self, events: List[Dict[str, Any]]) -> requests.Response:
        """
        Send a batch of events to the target system.

        Args:
            events: List of transformed event payloads

        Returns:
            Response object from the target system
        """
        endpoint = "/api/events/batch"
        self._log_request("POST", endpoint)
        url = self._build_url(endpoint)
        payload = {'events': events}
        return self.session.post(url, json=payload, timeout=self.timeout, allow_redirects=False)

    def health_check(self) -> requests.Response:
        """
        Check target system health.

        Returns:
            Response object
        """
        endpoint = "/api/health"
        self._log_request("GET", endpoint)
        url = self._build_url(endpoint)
        return self.session.get(url, timeout=self.timeout, allow_redirects=False)


def send_to_target_system(event: Dict[str, Any], config: Dict[str, Any]) -> requests.Response:
    """
    Helper function to send a single event to target system.

    Args:
        event: Transformed event
        config: Configuration dictionary

    Returns:
        Response object
    """
    client = TargetSystemClient(config)
    return client.send_event(event)


def send_batch_to_target_system(events: List[Dict[str, Any]], config: Dict[str, Any]) -> requests.Response:
    """
    Helper function to send batch of events to target system.

    Args:
        events: List of transformed events
        config: Configuration dictionary

    Returns:
        Response object
    """
    client = TargetSystemClient(config)
    return client.send_batch(events)


def create_target_client_from_env() -> Optional[TargetSystemClient]:
    """
    Create TargetSystemClient from environment variables.

    Returns:
        TargetSystemClient instance or None if not configured
    """
    import os
    from core.config import load_dotenv, read_config

    load_dotenv()
    config = read_config()

    target_url = config.get('target_system_url', '')
    if not target_url:
        return None

    return TargetSystemClient(config)