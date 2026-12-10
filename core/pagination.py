"""
Cursor-based pagination for mediator responses.

OpenFn loops over pages so each HTTP call stays short. page_size is capped
at MAX_PAGE_SIZE (1000); BATCH_SIZE (500) is the recommended default.
"""

import base64
import json
from typing import Any, List, Optional

DEFAULT_BATCH_SIZE = 500
MAX_PAGE_SIZE = 1000


def encode_cursor(offset: int) -> str:
    """Encode an offset into an opaque cursor token."""
    payload = json.dumps({"offset": offset}, separators=(",", ":"))
    return base64.urlsafe_b64encode(payload.encode()).decode().rstrip("=")


def decode_cursor(cursor: str) -> int:
    """Decode a cursor token back into an offset."""
    padded = cursor + "=" * (4 - len(cursor) % 4)
    data = json.loads(base64.urlsafe_b64decode(padded))
    return int(data["offset"])


def paginate(
    items: List[Any],
    page_size: int,
    cursor: Optional[str] = None,
) -> dict:
    """Paginate a list with cursor-based tokens.

    Returns a dict with items, next_cursor (or None), offset, page_size,
    and total.
    """
    effective_page_size = min(max(page_size, 1), MAX_PAGE_SIZE)
    offset = decode_cursor(cursor) if cursor else 0

    page = items[offset : offset + effective_page_size]
    next_offset = offset + len(page)

    next_cursor = encode_cursor(next_offset) if next_offset < len(items) else None

    return {
        "items": page,
        "next_cursor": next_cursor,
        "offset": offset,
        "page_size": len(page),
        "total": len(items),
    }
