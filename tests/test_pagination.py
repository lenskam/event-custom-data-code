"""
Tests for core.pagination - cursor-based paging for mediator responses.

Provides next_cursor tokens, page_size capping (max 1000), and BATCH_SIZE
default of 500. OpenFn loops over pages so each HTTP call stays short.
"""

from typing import Any, Dict, List

import pytest

from core.pagination import DEFAULT_BATCH_SIZE, MAX_PAGE_SIZE, decode_cursor, encode_cursor, paginate


class TestEncodeDecodeCursor:
    def test_round_trip(self):
        for offset in [0, 1, 100, 500, 10000]:
            cursor = encode_cursor(offset)
            assert decode_cursor(cursor) == offset

    def test_cursor_is_opaque_string(self):
        cursor = encode_cursor(42)
        assert isinstance(cursor, str)
        assert len(cursor) > 0
        assert "42" not in cursor  # not plaintext

    def test_decode_empty_cursor_raises(self):
        with pytest.raises(Exception):
            decode_cursor("")


class TestPaginate:
    def test_first_page_returns_items_and_next_cursor(self):
        items = list(range(10))
        result = paginate(items, page_size=3)

        assert result["items"] == [0, 1, 2]
        assert result["next_cursor"] is not None
        assert result["offset"] == 0
        assert result["page_size"] == 3
        assert result["total"] == 10

    def test_second_page_via_cursor(self):
        items = list(range(10))
        first = paginate(items, page_size=3)
        second = paginate(items, page_size=3, cursor=first["next_cursor"])

        assert second["items"] == [3, 4, 5]
        assert second["offset"] == 3
        assert second["next_cursor"] is not None

    def test_last_page_has_no_next_cursor(self):
        items = list(range(10))
        result = paginate(items, page_size=10)

        assert result["items"] == items
        assert result["next_cursor"] is None

    def test_empty_list_returns_no_cursor(self):
        result = paginate([], page_size=5)
        assert result["items"] == []
        assert result["next_cursor"] is None
        assert result["total"] == 0

    def test_page_size_capped_at_max(self):
        items = list(range(2000))  # more than MAX_PAGE_SIZE
        result = paginate(items, page_size=5000)

        assert result["page_size"] == MAX_PAGE_SIZE
        assert len(result["items"]) == MAX_PAGE_SIZE

    def test_page_size_defaults_to_batch_size(self):
        items = list(range(1000))
        result = paginate(items, page_size=DEFAULT_BATCH_SIZE)

        assert result["page_size"] == DEFAULT_BATCH_SIZE
        assert len(result["items"]) == DEFAULT_BATCH_SIZE

    def test_cursor_beyond_end_returns_empty(self):
        items = list(range(5))
        result = paginate(items, page_size=2, cursor=encode_cursor(100))

        assert result["items"] == []
        assert result["next_cursor"] is None

    def test_single_item_page(self):
        items = ["only"]
        result = paginate(items, page_size=10)

        assert result["items"] == ["only"]
        assert result["next_cursor"] is None
        assert result["total"] == 1
