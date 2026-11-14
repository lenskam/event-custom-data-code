"""
Unit tests for transformer module.
"""

import pytest


class TestTransformEvents:
    """Tests for transform_events function."""

    def test_transform_all_mapped(self, sample_events, sample_attr_map):
        """Test transformation when all orgUnits have mappings."""
        from core.transformer import transform_events

        # Use only events that have mappings
        events = sample_events[:3]  # First 3 have mappings

        result = transform_events(events, sample_attr_map)

        assert result["metadata"]["totalEvents"] == 3
        assert result["metadata"]["replacedCount"] == 3
        assert result["metadata"]["missingCount"] == 0

        # Check each event was transformed
        for event in result["events"]:
            assert event["orgUnit"].startswith("BUNEC")

    def test_transform_some_mapped(self, sample_events, sample_attr_map):
        """Test transformation when some orgUnits lack mappings."""
        from core.transformer import transform_events

        result = transform_events(sample_events, sample_attr_map)

        assert result["metadata"]["totalEvents"] == 4
        assert result["metadata"]["replacedCount"] == 3
        assert result["metadata"]["missingCount"] == 1

        # Check the unknown orgUnit was not transformed
        unknown_event = next(e for e in result["events"] if e["event"] == "evt004")
        assert unknown_event["orgUnit"] == "unknown_org_unit"

    def test_transform_empty_events(self, sample_attr_map):
        """Test transformation with empty events list."""
        from core.transformer import transform_events

        result = transform_events([], sample_attr_map)

        assert result["metadata"]["totalEvents"] == 0
        assert result["metadata"]["replacedCount"] == 0
        assert result["metadata"]["missingCount"] == 0
        assert result["events"] == []

    def test_transform_event_without_orgunit(self, sample_attr_map):
        """Test transformation when event has no orgUnit field."""
        from core.transformer import transform_events

        events = [{"event": "evt001", "dataValues": []}]

        result = transform_events(events, sample_attr_map)

        assert result["metadata"]["totalEvents"] == 1
        assert result["metadata"]["replacedCount"] == 0
        assert result["metadata"]["missingCount"] == 0
        # Event should be kept as-is
        assert result["events"][0]["event"] == "evt001"

    def test_transform_empty_attr_map(self, sample_events):
        """Test transformation with empty attribute map."""
        from core.transformer import transform_events

        result = transform_events(sample_events, {})

        assert result["metadata"]["totalEvents"] == 4
        assert result["metadata"]["replacedCount"] == 0
        assert result["metadata"]["missingCount"] == 4

        # All events should keep original orgUnit
        for event in result["events"]:
            assert not event["orgUnit"].startswith("BUNEC")

    def test_transform_preserves_other_fields(self, sample_events, sample_attr_map):
        """Test that transformation preserves all other event fields."""
        from core.transformer import transform_events

        result = transform_events(sample_events[:1], sample_attr_map)

        event = result["events"][0]
        assert event["event"] == "evt001"
        assert event["orgUnitName"] == "Health Facility A"
        assert event["occurredAt"] == "2025-11-01T10:00:00.000"
        assert event["programStage"] == "k0wtavEb314"
        assert len(event["dataValues"]) == 2
        # But orgUnit should be transformed
        assert event["orgUnit"] == "BUNEC001"


class TestTransformEventsEdgeCases:
    """Edge case tests for transform_events."""

    def test_transform_with_none_attr_map(self, sample_events):
        """Test transformation with None attribute map (should be treated as empty)."""
        from core.transformer import transform_events

        # This should not crash
        result = transform_events(sample_events, None)

        assert result["metadata"]["replacedCount"] == 0

    def test_transform_duplicate_orgunits(self, sample_attr_map):
        """Test transformation with multiple events for same orgUnit."""
        from core.transformer import transform_events

        events = [
            {"event": "evt1", "orgUnit": "cfCqpzvsgXZ"},
            {"event": "evt2", "orgUnit": "cfCqpzvsgXZ"},
            {"event": "evt3", "orgUnit": "cfCqpzvsgXZ"},
        ]

        result = transform_events(events, sample_attr_map)

        assert result["metadata"]["replacedCount"] == 3
        for event in result["events"]:
            assert event["orgUnit"] == "BUNEC001"