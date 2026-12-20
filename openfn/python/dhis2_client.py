"""
DHIS2 API client for OpenFN Python bridge.

Provides a simple REST client supporting multiple auth methods:
- Basic Auth (username/password)
- Personal Access Token (PAT) - Bearer token

Adapted from the mediator's core/dhis2_client.py for OpenFN job usage.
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
        self.base_url = base_url.rstrip('/')
        self.session = requests.Session()
        self.session.headers.update({
            'Accept': 'application/json',
            'Content-Type': 'application/json'
        })
        self.timeout = timeout
        self.session.verify = verify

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
        return cls(
            base_url=config.get('dhis2_base_url', ''),
            username=config.get('dhis2_user', ''),
            password=config.get('dhis2_pass', ''),
            pat=config.get('dhis2_pat', ''),
            timeout=timeout,
            verify=verify
        )

    def get(self, endpoint: str, params: Optional[Dict] = None) -> Dict[str, Any]:
        url = urljoin(self.base_url + '/', endpoint.lstrip('/'))
        logger.info(f"GET {url} params={params}")
        response = self.session.get(url, params=params, timeout=self.timeout)
        response.raise_for_status()
        return response.json()

    def put(self, endpoint: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        url = urljoin(self.base_url + '/', endpoint.lstrip('/'))
        logger.info(f"PUT {url}")
        response = self.session.put(url, json=payload, timeout=self.timeout)
        response.raise_for_status()
        return response.json()

    def patch(self, endpoint: str, uid: str, payload: Dict[str, Any]) -> Dict[str, Any]:
        url = urljoin(self.base_url + '/', f"{endpoint.lstrip('/')}/{uid}")
        logger.info(f"PATCH {url}")
        response = self.session.patch(url, json=payload, timeout=self.timeout)
        response.raise_for_status()
        return response.json()
