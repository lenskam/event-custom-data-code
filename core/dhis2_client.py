"""
DHIS2 API client for event-custom-data-code mediator.

Provides a simple REST client supporting multiple auth methods:
- Basic Auth (username/password)
- Personal Access Token (PAT) - Bearer token
"""

import logging
from typing import Dict, Any, Optional
from urllib.parse import urljoin

import requests

logger = logging.getLogger(__name__)


class DHIS2Client:
    """Simple DHIS2 API client supporting Basic Auth and PAT."""

    def __init__(
        self,
        base_url: str,
        username: str = "",
        password: str = "",
        pat: str = "",
        timeout: int = 30,
        verify: bool = True
    ):
        """
        Initialize DHIS2 client.

        Args:
            base_url: DHIS2 API base URL (e.g., https://dhis2.example.org/api)
            username: DHIS2 username for Basic Auth (optional if PAT provided)
            password: DHIS2 password for Basic Auth (optional if PAT provided)
            pat: DHIS2 Personal Access Token for Bearer auth (optional)
            timeout: Request timeout in seconds
            verify: Whether to verify SSL certificates (default True for security).
                   Set to False for self-signed certificates in test/dev environments only.
        """
        self.base_url = base_url.rstrip('/')
        self.session = requests.Session()
        self.session.headers.update({
            'Accept': 'application/json',
            'Content-Type': 'application/json'
        })
        self.timeout = timeout
        self.session.verify = verify

        # Set auth method: PAT (Bearer) takes priority over Basic Auth
        if pat:
            self.session.headers['Authorization'] = f'Bearer {pat}'
            logger.debug("Using PAT (Bearer token) authentication")
        elif username and password:
            self.session.auth = (username, password)
            logger.debug("Using Basic Auth authentication")
        else:
            logger.warning("No DHIS2 credentials provided - requests will fail")

    @classmethod
    def from_config(cls, config: Dict[str, str], timeout: int = 30, verify: bool = True) -> "DHIS2Client":
        """
        Create client from config dict (supports all auth methods).

        Config keys:
            - dhis2_base_url (required)
            - dhis2_user (for Basic Auth)
            - dhis2_pass (for Basic Auth)
            - dhis2_pat (for PAT Bearer token)

        Args:
            config: Configuration dictionary
            timeout: Request timeout in seconds
            verify: Whether to verify SSL certificates (set False for self-signed certs)

        Returns:
            Configured DHIS2Client instance
        """
        return cls(
            base_url=config.get('dhis2_base_url', ''),
            username=config.get('dhis2_user', ''),
            password=config.get('dhis2_pass', ''),
            pat=config.get('dhis2_pat', ''),
            timeout=timeout,
            verify=verify
        )

    def get(self, endpoint: str, params: Optional[Dict] = None) -> Dict[str, Any]:
        """
        GET request to DHIS2 API.

        Args:
            endpoint: API endpoint (e.g., 'api/events')
            params: Query parameters

        Returns:
            JSON response as dictionary

        Raises:
            requests.HTTPError: If request fails
        """
        url = urljoin(self.base_url + '/', endpoint.lstrip('/'))
        logger.info(f"GET {url} params={params}")
        response = self.session.get(url, params=params, timeout=self.timeout)
        response.raise_for_status()
        return response.json()

    def put(self, endpoint: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        PUT request to DHIS2 API (full object update).

        Args:
            endpoint: API endpoint (e.g., 'organisationUnits')
            payload: Full object payload

        Returns:
            JSON response as dictionary

        Raises:
            requests.HTTPError: If request fails
        """
        url = urljoin(self.base_url + '/', endpoint.lstrip('/'))
        logger.info(f"PUT {url}")
        response = self.session.put(url, json=payload, timeout=self.timeout)
        response.raise_for_status()
        return response.json()

    def put_metadata(self, endpoint: str, uid: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        PUT request to update a specific metadata object.

        Args:
            endpoint: API endpoint (e.g., 'organisationUnits')
            uid: Object identifier (id or code)
            payload: Full object payload including identifier

        Returns:
            JSON response as dictionary

        Raises:
            requests.HTTPError: If request fails
        """
        url = urljoin(self.base_url + '/', f"{endpoint.lstrip('/')}/{uid}")
        logger.info(f"PUT {url}")
        response = self.session.put(url, json=payload, timeout=self.timeout)
        response.raise_for_status()
        return response.json()

    def patch(self, endpoint: str, uid: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        """
        PATCH request for partial metadata update.

        Args:
            endpoint: API endpoint (e.g., 'organisationUnits')
            uid: Object identifier
            payload: Partial payload

        Returns:
            JSON response as dictionary

        Raises:
            requests.HTTPError: If request fails
        """
        url = urljoin(self.base_url + '/', f"{endpoint.lstrip('/')}/{uid}")
        logger.info(f"PATCH {url}")
        response = self.session.patch(url, json=payload, timeout=self.timeout)
        response.raise_for_status()
        return response.json()