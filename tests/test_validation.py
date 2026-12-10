"""
Unit tests for validation module (TDD - written first).
"""

import pytest
from typing import Dict, Any, List


class TestSchemaValidator:
    """Tests for SchemaValidator."""

    def test_valid_event_passes(self):
        """Test that a valid DHIS2 event passes schema validation."""
        from core.validation import SchemaValidator

        validator = SchemaValidator()
        event = {
            "event": "evt001",
            "orgUnit": "cfCqpzvsgXZ",
            "program": "prog123",
            "programStage": "stage456",
            "occurredAt": "2025-11-01T10:00:00.000",
            "status": "COMPLETED",
            "dataValues": [
                {"dataElement": "de1", "value": "100"},
                {"dataElement": "de2", "value": "200"}
            ]
        }

        result = validator.validate(event)
        assert result.is_valid is True
        assert len(result.errors) == 0

    def test_missing_required_field_fails(self):
        """Test that missing required field fails validation."""
        from core.validation import SchemaValidator

        validator = SchemaValidator()
        event = {
            "orgUnit": "cfCqpzvsgXZ",
            # missing "event" field
            "program": "prog123",
        }

        result = validator.validate(event)
        assert result.is_valid is False
        assert any("event" in e for e in result.errors)

    def test_wrong_type_fails(self):
        """Test that wrong field type fails validation."""
        from core.validation import SchemaValidator

        validator = SchemaValidator()
        event = {
            "event": "evt001",
            "orgUnit": "cfCqpzvsgXZ",
            "dataValues": "not-a-list"  # should be list
        }

        result = validator.validate(event)
        assert result.is_valid is False
        assert any("dataValues" in e for e in result.errors)

    def test_nested_data_values_validation(self):
        """Test validation of nested dataValues structure."""
        from core.validation import SchemaValidator

        validator = SchemaValidator()
        event = {
            "event": "evt001",
            "orgUnit": "cfCqpzvsgXZ",
            "dataValues": [
                {"dataElement": "de1"},  # missing "value"
                {"value": "100"}  # missing "dataElement"
            ]
        }

        result = validator.validate(event)
        assert result.is_valid is False
        assert len(result.errors) >= 2

    def test_extra_fields_allowed(self):
        """Test that extra fields not in schema are allowed (permissive)."""
        from core.validation import SchemaValidator

        validator = SchemaValidator()
        event = {
            "event": "evt001",
            "orgUnit": "cfCqpzvsgXZ",
            "program": "prog123",
            "programStage": "stage456",
            "extraField": "allowed"
        }

        result = validator.validate(event)
        assert result.is_valid is True


class TestDataQualityValidator:
    """Tests for DataQualityValidator."""

    def test_numeric_range_validation(self):
        """Test numeric range validation on data values."""
        from core.validation import DataQualityValidator

        rules = {
            "de1": {"type": "number", "min": 0, "max": 1000},
            "de2": {"type": "number", "min": -50, "max": 50}
        }
        validator = DataQualityValidator(rules)

        event = {
            "dataValues": [
                {"dataElement": "de1", "value": "500"},  # valid
                {"dataElement": "de2", "value": "25"}   # valid
            ]
        }
        result = validator.validate(event)
        assert result.is_valid is True

    def test_numeric_range_violation(self):
        """Test numeric range violation produces error."""
        from core.validation import DataQualityValidator

        rules = {"de1": {"type": "number", "min": 0, "max": 100}}
        validator = DataQualityValidator(rules)

        event = {
            "dataValues": [
                {"dataElement": "de1", "value": "150"}  # exceeds max
            ]
        }
        result = validator.validate(event)
        assert result.is_valid is False
        assert any("150" in e and "max" in e for e in result.errors)

    def test_enum_validation(self):
        """Test enum/allowed values validation."""
        from core.validation import DataQualityValidator

        rules = {"de1": {"type": "string", "enum": ["male", "female", "other"]}}
        validator = DataQualityValidator(rules)

        event = {
            "dataValues": [
                {"dataElement": "de1", "value": "male"},
                {"dataElement": "de1", "value": "female"}
            ]
        }
        result = validator.validate(event)
        assert result.is_valid is True

    def test_enum_violation(self):
        """Test enum violation produces error."""
        from core.validation import DataQualityValidator

        rules = {"de1": {"type": "string", "enum": ["A", "B", "C"]}}
        validator = DataQualityValidator(rules)

        event = {
            "dataValues": [
                {"dataElement": "de1", "value": "D"}  # not in enum
            ]
        }
        result = validator.validate(event)
        assert result.is_valid is False
        assert any("D" in e and "allowed" in e for e in result.errors)

    def test_date_format_validation(self):
        """Test date format validation."""
        from core.validation import DataQualityValidator

        rules = {"de1": {"type": "date", "format": "YYYY-MM-DD"}}
        validator = DataQualityValidator(rules)

        event = {
            "dataValues": [
                {"dataElement": "de1", "value": "2025-11-01"},
                {"dataElement": "de1", "value": "2025-01-15"}
            ]
        }
        result = validator.validate(event)
        assert result.is_valid is True

    def test_date_format_violation(self):
        """Test date format violation."""
        from core.validation import DataQualityValidator

        rules = {"de1": {"type": "date", "format": "YYYY-MM-DD"}}
        validator = DataQualityValidator(rules)

        event = {
            "dataValues": [
                {"dataElement": "de1", "value": "01-11-2025"}  # wrong format
            ]
        }
        result = validator.validate(event)
        assert result.is_valid is False

    def test_unknown_data_element_skipped(self):
        """Test that data elements without rules are skipped."""
        from core.validation import DataQualityValidator

        rules = {"de1": {"type": "number", "min": 0, "max": 100}}
        validator = DataQualityValidator(rules)

        event = {
            "dataValues": [
                {"dataElement": "de1", "value": "50"},
                {"dataElement": "de999", "value": "anything"}  # no rule
            ]
        }
        result = validator.validate(event)
        assert result.is_valid is True


class TestCrossFieldValidator:
    """Tests for CrossFieldValidator."""

    def test_conditional_required_field(self):
        """Test cross-field: if de1=pregnant then de2 required."""
        from core.validation import CrossFieldValidator

        rules = [
            {
                "if": {"dataElement": "de1", "value": "pregnant"},
                "then": {"dataElement": "de2", "required": True}
            }
        ]
        validator = CrossFieldValidator(rules)

        # de1=pregnant, de2 present - valid
        event = {
            "dataValues": [
                {"dataElement": "de1", "value": "pregnant"},
                {"dataElement": "de2", "value": "2025-06-01"}
            ]
        }
        result = validator.validate(event)
        assert result.is_valid is True

    def test_conditional_required_field_missing(self):
        """Test cross-field: if de1=pregnant then de2 required - missing."""
        from core.validation import CrossFieldValidator

        rules = [
            {
                "if": {"dataElement": "de1", "value": "pregnant"},
                "then": {"dataElement": "de2", "required": True}
            }
        ]
        validator = CrossFieldValidator(rules)

        # de1=pregnant, de2 missing - invalid
        event = {
            "dataValues": [
                {"dataElement": "de1", "value": "pregnant"}
            ]
        }
        result = validator.validate(event)
        assert result.is_valid is False
        assert any("de2" in e and "required" in e for e in result.errors)

    def test_conditional_enum(self):
        """Test cross-field: if de1=X then de2 must be in enum."""
        from core.validation import CrossFieldValidator

        rules = [
            {
                "if": {"dataElement": "de1", "value": "delivery"},
                "then": {"dataElement": "de2", "enum": ["vaginal", "c-section"]}
            }
        ]
        validator = CrossFieldValidator(rules)

        event = {
            "dataValues": [
                {"dataElement": "de1", "value": "delivery"},
                {"dataElement": "de2", "value": "vaginal"}
            ]
        }
        result = validator.validate(event)
        assert result.is_valid is True

    def test_conditional_enum_violation(self):
        """Test cross-field enum violation."""
        from core.validation import CrossFieldValidator

        rules = [
            {
                "if": {"dataElement": "de1", "value": "delivery"},
                "then": {"dataElement": "de2", "enum": ["vaginal", "c-section"]}
            }
        ]
        validator = CrossFieldValidator(rules)

        event = {
            "dataValues": [
                {"dataElement": "de1", "value": "delivery"},
                {"dataElement": "de2", "value": "home"}  # not in enum
            ]
        }
        result = validator.validate(event)
        assert result.is_valid is False

    def test_multiple_conditions(self):
        """Test multiple cross-field conditions."""
        from core.validation import CrossFieldValidator

        rules = [
            {
                "if": {"dataElement": "de1", "value": "A"},
                "then": {"dataElement": "de2", "required": True}
            },
            {
                "if": {"dataElement": "de3", "value": "yes"},
                "then": {"dataElement": "de4", "enum": ["X", "Y"]}
            }
        ]
        validator = CrossFieldValidator(rules)

        event = {
            "dataValues": [
                {"dataElement": "de1", "value": "A"},
                {"dataElement": "de2", "value": "present"},
                {"dataElement": "de3", "value": "yes"},
                {"dataElement": "de4", "value": "X"}
            ]
        }
        result = validator.validate(event)
        assert result.is_valid is True


class TestCustomValidator:
    """Tests for CustomValidator (pluggable functions)."""

    def test_register_and_execute_custom_validator(self):
        """Test registering and executing a custom validator function."""
        from core.validation import CustomValidator

        validator = CustomValidator()

        def check_even(event: Dict) -> List[str]:
            errors = []
            for dv in event.get("dataValues", []):
                if dv.get("dataElement") == "de1":
                    try:
                        val = int(dv.get("value", 0))
                        if val % 2 != 0:
                            errors.append(f"de1 value {val} must be even")
                    except ValueError:
                        errors.append(f"de1 value {dv.get('value')} not a number")
            return errors

        validator.register("even_check", check_even)

        event = {"dataValues": [{"dataElement": "de1", "value": "4"}]}
        result = validator.validate(event)
        assert result.is_valid is True

    def test_custom_validator_failure(self):
        """Test custom validator returning errors."""
        from core.validation import CustomValidator

        validator = CustomValidator()

        def check_even(event: Dict) -> List[str]:
            errors = []
            for dv in event.get("dataValues", []):
                if dv.get("dataElement") == "de1":
                    val = int(dv.get("value", 0))
                    if val % 2 != 0:
                        errors.append(f"de1 value {val} must be even")
            return errors

        validator.register("even_check", check_even)

        event = {"dataValues": [{"dataElement": "de1", "value": "5"}]}
        result = validator.validate(event)
        assert result.is_valid is False
        assert any("even" in e for e in result.errors)

    def test_multiple_custom_validators(self):
        """Test multiple custom validators."""
        from core.validation import CustomValidator

        validator = CustomValidator()

        def check_positive(event: Dict) -> List[str]:
            errors = []
            for dv in event.get("dataValues", []):
                if dv.get("dataElement") == "de1":
                    if int(dv.get("value", 0)) < 0:
                        errors.append("de1 must be positive")
            return errors

        def check_max_100(event: Dict) -> List[str]:
            errors = []
            for dv in event.get("dataValues", []):
                if dv.get("dataElement") == "de1":
                    if int(dv.get("value", 0)) > 100:
                        errors.append("de1 must be <= 100")
            return errors

        validator.register("positive", check_positive)
        validator.register("max_100", check_max_100)

        event = {"dataValues": [{"dataElement": "de1", "value": "50"}]}
        result = validator.validate(event)
        assert result.is_valid is True

        event = {"dataValues": [{"dataElement": "de1", "value": "-5"}]}
        result = validator.validate(event)
        assert result.is_valid is False
        assert any("positive" in e for e in result.errors)


class TestValidationResult:
    """Tests for ValidationResult dataclass."""

    def test_result_structure(self):
        """Test ValidationResult has expected structure."""
        from core.validation import ValidationResult

        result = ValidationResult(
            is_valid=True,
            errors=[],
            warnings=["warning1"]
        )
        assert result.is_valid is True
        assert result.errors == []
        assert result.warnings == ["warning1"]

    def test_result_with_errors(self):
        """Test ValidationResult with errors."""
        from core.validation import ValidationResult

        result = ValidationResult(
            is_valid=False,
            errors=["error1", "error2"],
            warnings=[]
        )
        assert result.is_valid is False
        assert len(result.errors) == 2


class TestValidationPipeline:
    """Tests for ValidationPipeline (orchestrates all validators)."""

    def test_pipeline_runs_all_validators(self):
        """Test pipeline runs schema, quality, cross-field, custom."""
        from core.validation import (
            ValidationPipeline, SchemaValidator,
            DataQualityValidator, CrossFieldValidator, CustomValidator
        )

        schema_validator = SchemaValidator()
        quality_validator = DataQualityValidator({"de1": {"type": "number", "min": 0, "max": 100}})
        cross_validator = CrossFieldValidator([
            {"if": {"dataElement": "de1", "value": "high"}, "then": {"dataElement": "de2", "required": True}}
        ])
        custom_validator = CustomValidator()
        custom_validator.register("check", lambda e: [] if int(e.get("dataValues", [{}])[0].get("value", 0)) <= 50 else ["too high"])

        pipeline = ValidationPipeline(
            schema_validator=schema_validator,
            quality_validator=quality_validator,
            cross_validator=cross_validator,
            custom_validator=custom_validator
        )

        event = {
            "event": "evt001",
            "orgUnit": "ou1",
            "program": "prog123",
            "programStage": "stage456",
            "dataValues": [
                {"dataElement": "de1", "value": "50"},
                {"dataElement": "de2", "value": "present"}
            ]
        }
        result = pipeline.validate(event)
        assert result.is_valid is True

    def test_pipeline_aggregates_errors(self):
        """Test pipeline aggregates errors from all validators."""
        from core.validation import (
            ValidationPipeline, SchemaValidator,
            DataQualityValidator, CrossFieldValidator, CustomValidator
        )

        schema_validator = SchemaValidator()
        quality_validator = DataQualityValidator({"de1": {"type": "number", "min": 0, "max": 100}})
        cross_validator = CrossFieldValidator([
            {"if": {"dataElement": "de1", "value": "high"}, "then": {"dataElement": "de2", "required": True}}
        ])
        custom_validator = CustomValidator()
        custom_validator.register("check", lambda e: ["custom error"])

        pipeline = ValidationPipeline(
            schema_validator=schema_validator,
            quality_validator=quality_validator,
            cross_validator=cross_validator,
            custom_validator=custom_validator
        )

        # Missing required event field + value out of range + custom error
        event = {
            "orgUnit": "ou1",
            "dataValues": [
                {"dataElement": "de1", "value": "150"}  # out of range
            ]
        }
        result = pipeline.validate(event)
        assert result.is_valid is False
        assert len(result.errors) >= 3  # schema + quality + custom

    def test_pipeline_strict_mode(self):
        """Test pipeline strict mode (warnings become errors)."""
        from core.validation import ValidationPipeline, SchemaValidator

        schema_validator = SchemaValidator()
        pipeline = ValidationPipeline(
            schema_validator=schema_validator,
            strict=True
        )

        event = {"event": "evt001", "orgUnit": "ou1", "program": "prog123", "programStage": "stage456", "extraField": "allowed"}
        result = pipeline.validate(event)
        assert result.is_valid is True  # extra fields allowed even in strict


class TestValidationConfig:
    """Tests for validation configuration loading."""

    def test_load_rules_from_json(self):
        """Test loading validation rules from JSON file."""
        from core.validation import load_validation_rules
        import tempfile
        import json

        rules = {
            "schema": {"required": ["event", "orgUnit", "program"]},
            "quality": {"de1": {"type": "number", "min": 0, "max": 100}},
            "cross_field": [
                {"if": {"dataElement": "de1", "value": "X"}, "then": {"dataElement": "de2", "required": True}}
            ],
            "custom": ["custom_validator_name"]
        }

        with tempfile.NamedTemporaryFile(mode="w", suffix=".json", delete=False) as f:
            json.dump(rules, f)
            temp_path = f.name

        try:
            loaded = load_validation_rules(temp_path)
            assert loaded["schema"]["required"] == ["event", "orgUnit", "program"]
            assert loaded["quality"]["de1"]["max"] == 100
        finally:
            import os
            os.unlink(temp_path)

    def test_load_rules_missing_file_returns_defaults(self):
        """Test missing rules file returns empty/default config."""
        from core.validation import load_validation_rules

        loaded = load_validation_rules("/nonexistent/path.json")
        assert loaded == {"schema": {}, "quality": {}, "cross_field": [], "custom": []}


class TestValidationIntegration:
    """Integration tests for validation in transformer pipeline."""

    def test_validate_before_transform(self):
        """Test validation runs on raw DHIS2 events before transformation."""
        from core.validation import ValidationPipeline, SchemaValidator
        from core.transformer import transform_events

        schema_validator = SchemaValidator()
        pipeline = ValidationPipeline(schema_validator=schema_validator)

        # Raw event from DHIS2
        raw_event = {
            "event": "evt001",
            "orgUnit": "cfCqpzvsgXZ",
            "program": "prog123",
            "programStage": "stage456",
            "dataValues": [{"dataElement": "de1", "value": "100"}]
        }

        # Validate first
        result = pipeline.validate(raw_event)
        assert result.is_valid is True

        # Then transform
        attr_map = {"cfCqpzvsgXZ": "BUNEC001"}
        transformed = transform_events([raw_event], attr_map)
        assert transformed["events"][0]["orgUnit"] == "BUNEC001"

    def test_validate_after_transform(self):
        """Test validation runs on transformed events."""
        from core.validation import ValidationPipeline, SchemaValidator
        from core.transformer import transform_events, transform_data_values

        schema_validator = SchemaValidator()
        pipeline = ValidationPipeline(schema_validator=schema_validator)

        raw_event = {
            "event": "evt001",
            "orgUnit": "cfCqpzvsgXZ",
            "program": "prog123",
            "programStage": "stage456",
            "dataValues": [{"dataElement": "de1", "value": "100"}]
        }

        attr_map = {"cfCqpzvsgXZ": "BUNEC001"}
        transformed = transform_events([raw_event], attr_map)

        de_map = {"de1": "SIGEC_DE_001"}
        de_transformed = transform_data_values(transformed["events"], dataelement_map=de_map)

        # Validate transformed event
        result = pipeline.validate(de_transformed["events"][0])
        assert result.is_valid is True
        assert de_transformed["events"][0]["orgUnit"] == "BUNEC001"
        assert de_transformed["events"][0]["dataValues"][0]["dataElement"] == "SIGEC_DE_001"