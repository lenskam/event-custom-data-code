"""
Tests for core.admin_auth - admin bearer token validation.
"""

import os
from unittest.mock import patch

import pytest

from core.admin_auth import (
    get_admin_token,
    extract_bearer_token,
    validate_bearer_token,
)


class TestExtractBearerToken:
    def test_extracts_bearer_token(self):
        assert extract_bearer_token('Bearer abc123') == 'abc123'

    def test_handles_extra_whitespace(self):
        assert extract_bearer_token('  Bearer   token-with-spaces  ') == 'token-with-spaces'

    def test_returns_none_for_missing_header(self):
        assert extract_bearer_token(None) is None
        assert extract_bearer_token('') is None

    def test_returns_none_for_non_bearer_scheme(self):
        assert extract_bearer_token('Basic abc123') is None
        assert extract_bearer_token('Token abc123') is None
        assert extract_bearer_token('Bearer') is None
        assert extract_bearer_token('bearer') is None  # no token part


class TestGetAdminToken:
    def test_returns_token_when_configured(self):
        with patch.dict(os.environ, {'ADMIN_BEARER_TOKEN': 'secret-token'}, clear=False):
            assert get_admin_token() == 'secret-token'

    def test_returns_none_when_not_configured(self):
        with patch.dict(os.environ, {}, clear=True):
            # clear=True removes ADMIN_BEARER_TOKEN if present
            os.environ.pop('ADMIN_BEARER_TOKEN', None)
            assert get_admin_token() is None


class TestValidateBearerToken:
    def test_returns_true_for_matching_token(self):
        with patch.dict(os.environ, {'ADMIN_BEARER_TOKEN': 'my-secret-token'}):
            assert validate_bearer_token('Bearer my-secret-token') is True

    def test_returns_false_for_wrong_token(self):
        with patch.dict(os.environ, {'ADMIN_BEARER_TOKEN': 'my-secret-token'}):
            assert validate_bearer_token('Bearer wrong-token') is False

    def test_returns_false_for_missing_header(self):
        with patch.dict(os.environ, {'ADMIN_BEARER_TOKEN': 'my-secret-token'}):
            assert validate_bearer_token(None) is False

    def test_returns_false_for_non_bearer(self):
        with patch.dict(os.environ, {'ADMIN_BEARER_TOKEN': 'my-secret-token'}):
            assert validate_bearer_token('Basic abc') is False

    def test_fails_closed_when_no_token_configured(self):
        # No ADMIN_BEARER_TOKEN -> even a matching-looking header is rejected
        with patch.dict(os.environ, {}, clear=True):
            os.environ.pop('ADMIN_BEARER_TOKEN', None)
            assert validate_bearer_token('Bearer anything') is False

    def test_is_case_insensitive_on_bearer_scheme(self):
        with patch.dict(os.environ, {'ADMIN_BEARER_TOKEN': 'tok'}):
            assert validate_bearer_token('bearer tok') is True
            assert validate_bearer_token('BEARER tok') is True
