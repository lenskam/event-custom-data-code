"""
Unit tests for DHIS2 client module.
"""

from unittest.mock import MagicMock, patch

import pytest
import requests


class TestDHIS2Client:
    """Tests for DHIS2Client class."""

    def test_client_initialization(self):
        """Test DHIS2Client initialization."""
        from core.dhis2_client import DHIS2Client

        client = DHIS2Client(
            base_url="https://test.dhis2.org/api",
            username="testuser",
            password="testpass",
            timeout=60
        )

        assert client.base_url == "https://test.dhis2.org/api"
        assert client.timeout == 60
        assert client.session.auth == ("testuser", "testpass")
        assert client.session.headers["Accept"] == "application/json"
        assert client.session.headers["Content-Type"] == "application/json"

    def test_client_strips_trailing_slash(self):
        """Test that base_url trailing slash is stripped."""
        from core.dhis2_client import DHIS2Client

        client = DHIS2Client(
            base_url="https://test.dhis2.org/api/",
            username="testuser",
            password="testpass"
        )

        assert client.base_url == "https://test.dhis2.org/api"

    @patch("core.dhis2_client.requests.Session")
    def test_get_success(self, mock_session_class):
        """Test successful GET request."""
        from core.dhis2_client import DHIS2Client

        # Setup mock
        mock_session = MagicMock()
        mock_session_class.return_value = mock_session
        mock_response = MagicMock()
        mock_response.json.return_value = {"data": "test"}
        mock_response.raise_for_status.return_value = None
        mock_session.get.return_value = mock_response

        client = DHIS2Client(
            base_url="https://test.dhis2.org/api",
            username="testuser",
            password="testpass"
        )

        result = client.get("api/events", params={"fields": "id"})

        assert result == {"data": "test"}
        mock_session.get.assert_called_once_with(
            "https://test.dhis2.org/api/api/events",
            params={"fields": "id"},
            timeout=30
        )

    @patch("core.dhis2_client.requests.Session")
    def test_get_http_error(self, mock_session_class):
        """Test GET request with HTTP error."""
        from core.dhis2_client import DHIS2Client

        # Setup mock
        mock_session = MagicMock()
        mock_session_class.return_value = mock_session
        mock_response = MagicMock()
        mock_response.raise_for_status.side_effect = requests.HTTPError("401 Unauthorized")
        mock_session.get.return_value = mock_response

        client = DHIS2Client(
            base_url="https://test.dhis2.org/api",
            username="testuser",
            password="testpass"
        )

        with pytest.raises(requests.HTTPError):
            client.get("api/events")

    @patch("core.dhis2_client.requests.Session")
    def test_get_url_construction(self, mock_session_class):
        """Test URL construction for various endpoints."""
        from core.dhis2_client import DHIS2Client

        mock_session = MagicMock()
        mock_session_class.return_value = mock_session
        mock_response = MagicMock()
        mock_response.json.return_value = {}
        mock_response.raise_for_status.return_value = None
        mock_session.get.return_value = mock_response

        client = DHIS2Client(
            base_url="https://test.dhis2.org/api",
            username="testuser",
            password="testpass"
        )

        # Test various endpoint formats
        client.get("api/events")
        assert mock_session.get.call_args[0][0] == "https://test.dhis2.org/api/api/events"

        client.get("/api/orgUnits")
        assert mock_session.get.call_args[0][0] == "https://test.dhis2.org/api/api/orgUnits"

        client.get("api/tracker/events")
        assert mock_session.get.call_args[0][0] == "https://test.dhis2.org/api/api/tracker/events"