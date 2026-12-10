"""
Admin authentication for protected mediator endpoints.

Validates a bearer token (ADMIN_BEARER_TOKEN env var) against the
Authorization header of admin requests. Fails closed when no token is
configured.
"""

import os
from typing import Optional

_ADMIN_TOKEN_ENV = 'ADMIN_BEARER_TOKEN'


def get_admin_token() -> Optional[str]:
    """Return the configured admin bearer token, or None if not set."""
    return os.getenv(_ADMIN_TOKEN_ENV)


def extract_bearer_token(auth_header: Optional[str]) -> Optional[str]:
    """
    Extract the bearer token from an 'Authorization: Bearer <token>' header.

    Returns None when the header is missing, not a Bearer scheme, or empty.
    """
    if not auth_header:
        return None
    parts = auth_header.strip().split()
    if len(parts) == 2 and parts[0].lower() == 'bearer':
        return parts[1]
    return None


def validate_bearer_token(auth_header: Optional[str]) -> bool:
    """
    Validate the Authorization header against the configured admin token.

    Returns True only when a token is configured and the header carries a
    matching bearer token. Fails closed (False) when no token is configured.
    """
    expected = get_admin_token()
    if not expected:
        return False

    provided = extract_bearer_token(auth_header)
    if not provided:
        return False

    return provided == expected
