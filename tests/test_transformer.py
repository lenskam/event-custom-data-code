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


class TestTransformCEC:
    """Tests for CEC attachment in transform_events."""

    def test_transform_with_cec_map(self, sample_events, sample_attr_map, sample_cec_map):
        """Test CEC values are attached to events."""
        from core.transformer import transform_events

        events = sample_events[:3]
        result = transform_events(events, sample_attr_map, cec_map=sample_cec_map, transform_cec=True)

        assert result["metadata"]["cecReplacedCount"] == 3
        assert result["metadata"]["cecMissingCount"] == 0

        for event in result["events"]:
            assert "cec" in event
            assert event["cec"].startswith("CEC")

    def test_transform_with_cec_missing(self, sample_events, sample_attr_map, sample_cec_map):
        """Test CEC missing for orgUnits not in cec_map."""
        from core.transformer import transform_events

        result = transform_events(sample_events, sample_attr_map, cec_map=sample_cec_map, transform_cec=True)

        # evt004 has orgUnit "unknown_org_unit" not in cec_map
        assert result["metadata"]["cecMissingCount"] == 1
        assert result["metadata"]["cecReplacedCount"] == 3

    def test_transform_cec_disabled(self, sample_events, sample_attr_map, sample_cec_map):
        """Test CEC attachment is skipped when transform_cec=False."""
        from core.transformer import transform_events

        result = transform_events(sample_events, sample_attr_map, cec_map=sample_cec_map, transform_cec=False)

        assert result["metadata"]["cecReplacedCount"] == 0
        assert result["metadata"]["cecMissingCount"] == 0
        for event in result["events"]:
            assert "cec" not in event

    def test_transform_cec_none_map(self, sample_events, sample_attr_map):
        """Test CEC with None map is handled gracefully."""
        from core.transformer import transform_events

        result = transform_events(sample_events, sample_attr_map, cec_map=None, transform_cec=True)

        assert result["metadata"]["cecReplacedCount"] == 0
        assert result["metadata"]["cecMissingCount"] == 0


class TestTransformDataValues:
    """Tests for DataElement and Option transformation in transform_data_values."""

    def test_transform_dataelements_and_options(self, sample_events, sample_dataelement_map, sample_option_map):
        """Test data element IDs and option codes are replaced."""
        from core.transformer import transform_data_values

        result = transform_data_values(
            sample_events,
            dataelement_map=sample_dataelement_map,
            option_map=sample_option_map,
            transform_dataelements=True,
            transform_options=True
        )

        assert result["metadata"]["eventsWithDataValues"] == 4
        assert result["metadata"]["dataelementReplacedCount"] == 8  # 2 per event × 4 events
        assert result["metadata"]["dataelementMissingCount"] == 0
        assert result["metadata"]["optionReplacedCount"] == 0  # No option codes match in sample data
        assert result["metadata"]["optionMissingCount"] == 8  # 2 values per event × 4 events, none match option codes

        # Check data elements were replaced
        for event in result["events"]:
            for dv in event["dataValues"]:
                assert dv["dataElement"].startswith("SIGEC_DE_")

    def test_transform_dataelements_missing(self, sample_events, sample_option_map):
        """Test data elements without mappings are kept."""
        from core.transformer import transform_data_values

        # No dataelement_map provided (empty)
        result = transform_data_values(
            sample_events,
            dataelement_map={},
            option_map=sample_option_map,
            transform_dataelements=True,
            transform_options=True
        )

        assert result["metadata"]["dataelementReplacedCount"] == 0
        assert result["metadata"]["dataelementMissingCount"] == 8  # 2 per event × 4 events

        # Data elements should be unchanged
        for event in result["events"]:
            for dv in event["dataValues"]:
                assert dv["dataElement"] in ("de1", "de2")

    def test_transform_options_with_matching_values(self, sample_dataelement_map, sample_option_map):
        """Test option code values are replaced when they match."""
        from core.transformer import transform_data_values

        events = [
            {
                "event": "evt001",
                "orgUnit": "cfCqpzvsgXZ",
                "dataValues": [
                    {"dataElement": "de1", "value": "ANC1"},
                    {"dataElement": "de2", "value": "DEL1"},
                ],
            }
        ]

        result = transform_data_values(
            events,
            dataelement_map=sample_dataelement_map,
            option_map=sample_option_map,
            transform_dataelements=True,
            transform_options=True
        )

        assert result["metadata"]["optionReplacedCount"] == 2
        assert result["metadata"]["optionMissingCount"] == 0

        dv_values = [dv["value"] for dv in result["events"][0]["dataValues"]]
        assert "SIGEC_ANC_1" in dv_values
        assert "SIGEC_DEL_1" in dv_values

    def test_transform_dataelements_disabled(self, sample_events, sample_dataelement_map, sample_option_map):
        """Test data element transformation is skipped when disabled."""
        from core.transformer import transform_data_values

        result = transform_data_values(
            sample_events,
            dataelement_map=sample_dataelement_map,
            option_map=sample_option_map,
            transform_dataelements=False,
            transform_options=True
        )

        assert result["metadata"]["dataelementReplacedCount"] == 0
        # Data elements should be unchanged
        for event in result["events"]:
            for dv in event["dataValues"]:
                assert dv["dataElement"] in ("de1", "de2")

    def test_transform_options_disabled(self, sample_events, sample_dataelement_map, sample_option_map):
        """Test option transformation is skipped when disabled."""
        from core.transformer import transform_data_values

        events = [
            {
                "event": "evt001",
                "orgUnit": "cfCqpzvsgXZ",
                "dataValues": [
                    {"dataElement": "de1", "value": "ANC1"},
                ],
            }
        ]

        result = transform_data_values(
            events,
            dataelement_map=sample_dataelement_map,
            option_map=sample_option_map,
            transform_dataelements=True,
            transform_options=False
        )

        assert result["metadata"]["optionReplacedCount"] == 0
        assert result["events"][0]["dataValues"][0]["value"] == "ANC1"

    def test_transform_data_values_empty_events(self, sample_dataelement_map, sample_option_map):
        """Test transform_data_values with empty events list."""
        from core.transformer import transform_data_values

        result = transform_data_values(
            [],
            dataelement_map=sample_dataelement_map,
            option_map=sample_option_map,
        )

        assert result["metadata"]["eventsWithDataValues"] == 0
        assert result["metadata"]["dataelementReplacedCount"] == 0
        assert result["metadata"]["optionReplacedCount"] == 0
        assert result["events"] == []

    def test_transform_data_values_none_maps(self, sample_events):
        """Test transform_data_values with None maps."""
        from core.transformer import transform_data_values

        result = transform_data_values(
            sample_events,
            dataelement_map=None,
            option_map=None,
        )

        assert result["metadata"]["dataelementReplacedCount"] == 0
        assert result["metadata"]["optionReplacedCount"] == 0
        # All data should be unchanged
        for event in result["events"]:
            for dv in event["dataValues"]:
                assert dv["dataElement"] in ("de1", "de2")