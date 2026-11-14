"""
DHIS2 API client for event-orgunit-custom-code mediator.

Provides a simple REST client with Basic Auth for DHIS2 API.
"""

import logging
from typing import Dict, Any, Optional
from urllib.parse import urljoin

import requests

logger = logging.getLogger(__name__)


class DHIS2Client:
    """Simple DHIS2 API client with Basic Auth."""

    def __init__(self, base_url: str, username: str, password: str, timeout: int = 30):
        """
        Initialize DHIS2 client.

        Args:
            base_url: DHIS2 API base URL (e.g., https://dhis2.example.org/api)
            username: DHIS2 username for Basic Auth
            password: DHIS2 password for Basic Auth
            timeout: Request timeout in seconds
        """
        self.base_url = base_url.rstrip('/')
        self.session = requests.Session()
        self.session.auth = (username, password)
        self.session.headers.update({
            'Accept': 'application/json',
            'Content-Type': 'application/json'
        })
        self.timeout = timeout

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