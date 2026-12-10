"""
Validation module for event-custom-data-code mediator.

Provides comprehensive validation framework:
- Schema validation (required fields, types, nested structures)
- Data quality validation (ranges, formats, enums)
- Cross-field validation (conditional rules)
- Custom validation functions (pluggable)
- Validation pipeline to orchestrate all validators
"""

import json
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Union


@dataclass
class ValidationResult:
    """Result of a validation operation."""
    is_valid: bool
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)

    def add_error(self, error: str) -> None:
        """Add an error and mark as invalid."""
        self.errors.append(error)
        self.is_valid = False

    def add_warning(self, warning: str) -> None:
        """Add a warning (does not affect validity)."""
        self.warnings.append(warning)

    def merge(self, other: "ValidationResult") -> None:
        """Merge another validation result into this one."""
        if not other.is_valid:
            self.is_valid = False
        self.errors.extend(other.errors)
        self.warnings.extend(other.warnings)


class SchemaValidator:
    """Validates event structure against a schema."""

    # Default required fields for DHIS2 events
    DEFAULT_REQUIRED_FIELDS = ["event", "orgUnit", "program", "programStage"]
    DEFAULT_DATA_VALUE_REQUIRED = ["dataElement", "value"]

    def __init__(
        self,
        required_fields: Optional[List[str]] = None,
        data_value_required: Optional[List[str]] = None
    ):
        self.required_fields = required_fields or self.DEFAULT_REQUIRED_FIELDS
        self.data_value_required = data_value_required or self.DEFAULT_DATA_VALUE_REQUIRED

    def validate(self, event: Dict[str, Any]) -> ValidationResult:
        """Validate an event against the schema."""
        result = ValidationResult(is_valid=True)

        if not isinstance(event, dict):
            result.add_error("Event must be a dictionary")
            return result

        # Check required top-level fields
        for field_name in self.required_fields:
            if field_name not in event or event[field_name] is None:
                result.add_error(f"Missing required field: {field_name}")

        # Validate dataValues if present
        if "dataValues" in event:
            data_values = event["dataValues"]
            if not isinstance(data_values, list):
                result.add_error("dataValues must be a list")
            else:
                for i, dv in enumerate(data_values):
                    if not isinstance(dv, dict):
                        result.add_error(f"dataValues[{i}] must be a dictionary")
                        continue
                    for req_field in self.data_value_required:
                        if req_field not in dv or dv[req_field] is None:
                            result.add_error(f"dataValues[{i}] missing required field: {req_field}")

        return result


class DataQualityValidator:
    """Validates data quality: ranges, formats, enums."""

    def __init__(self, rules: Dict[str, Dict[str, Any]]):
        """
        Initialize with validation rules per data element.

        Rules format:
        {
            "de1": {
                "type": "number",      # number, string, date, boolean
                "min": 0,              # for numbers
                "max": 100,            # for numbers
                "enum": ["A", "B"],    # for strings
                "format": "YYYY-MM-DD" # for dates
            }
        }
        """
        self.rules = rules

    def validate(self, event: Dict[str, Any]) -> ValidationResult:
        """Validate data values against quality rules."""
        result = ValidationResult(is_valid=True)

        data_values = event.get("dataValues", [])
        if not isinstance(data_values, list):
            return result

        for i, dv in enumerate(data_values):
            if not isinstance(dv, dict):
                continue

            de = dv.get("dataElement")
            value = dv.get("value")

            if de not in self.rules:
                continue  # No rules for this data element

            rule = self.rules[de]
            self._validate_value(de, value, rule, i, result)

        return result

    def _validate_value(
        self,
        de: str,
        value: Any,
        rule: Dict[str, Any],
        index: int,
        result: ValidationResult
    ) -> None:
        """Validate a single value against its rule."""
        vtype = rule.get("type", "string")

        if value is None or value == "":
            return  # Skip empty values

        if vtype == "number":
            self._validate_number(de, value, rule, index, result)
        elif vtype == "string":
            self._validate_string(de, value, rule, index, result)
        elif vtype == "date":
            self._validate_date(de, value, rule, index, result)
        elif vtype == "boolean":
            self._validate_boolean(de, value, rule, index, result)

    def _validate_number(
        self,
        de: str,
        value: Any,
        rule: Dict[str, Any],
        index: int,
        result: ValidationResult
    ) -> None:
        """Validate numeric value."""
        try:
            num = float(value)
        except (ValueError, TypeError):
            result.add_error(f"dataValues[{index}] ({de}): value '{value}' is not a valid number")
            return

        if "min" in rule and num < rule["min"]:
            result.add_error(f"dataValues[{index}] ({de}): value {num} is below minimum {rule['min']}")
        if "max" in rule and num > rule["max"]:
            result.add_error(f"dataValues[{index}] ({de}): value {num} exceeds maximum {rule['max']}")

    def _validate_string(
        self,
        de: str,
        value: Any,
        rule: Dict[str, Any],
        index: int,
        result: ValidationResult
    ) -> None:
        """Validate string value."""
        val_str = str(value)
        if "enum" in rule:
            allowed = rule["enum"]
            if val_str not in allowed:
                result.add_error(f"dataValues[{index}] ({de}): value '{val_str}' not in allowed values {allowed}")

    def _validate_date(
        self,
        de: str,
        value: Any,
        rule: Dict[str, Any],
        index: int,
        result: ValidationResult
    ) -> None:
        """Validate date value."""
        val_str = str(value)
        fmt = rule.get("format", "YYYY-MM-DD")

        # Convert format to regex
        if fmt == "YYYY-MM-DD":
            pattern = r"^\d{4}-\d{2}-\d{2}$"
            if not re.match(pattern, val_str):
                result.add_error(f"dataValues[{index}] ({de}): value '{val_str}' does not match format {fmt}")
                return
            # Validate actual date
            try:
                datetime.strptime(val_str, "%Y-%m-%d")
            except ValueError:
                result.add_error(f"dataValues[{index}] ({de}): value '{val_str}' is not a valid date")
        elif fmt == "YYYY-MM-DDTHH:mm:ss.SSS":
            pattern = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}$"
            if not re.match(pattern, val_str):
                result.add_error(f"dataValues[{index}] ({de}): value '{val_str}' does not match format {fmt}")

    def _validate_boolean(
        self,
        de: str,
        value: Any,
        rule: Dict[str, Any],
        index: int,
        result: ValidationResult
    ) -> None:
        """Validate boolean value."""
        val_str = str(value).lower()
        if val_str not in ("true", "false", "1", "0", "yes", "no"):
            result.add_error(f"dataValues[{index}] ({de}): value '{value}' is not a valid boolean")


class CrossFieldValidator:
    """Validates cross-field conditions."""

    def __init__(self, rules: List[Dict[str, Any]]):
        """
        Initialize with cross-field validation rules.

        Rules format:
        [
            {
                "if": {"dataElement": "de1", "value": "pregnant"},
                "then": {"dataElement": "de2", "required": True}
            },
            {
                "if": {"dataElement": "de1", "value": "delivery"},
                "then": {"dataElement": "de2", "enum": ["vaginal", "c-section"]}
            }
        ]
        """
        self.rules = rules

    def validate(self, event: Dict[str, Any]) -> ValidationResult:
        """Validate cross-field conditions."""
        result = ValidationResult(is_valid=True)

        data_values = event.get("dataValues", [])
        if not isinstance(data_values, list):
            return result

        # Build lookup for quick access
        dv_by_de = {}
        for dv in data_values:
            if isinstance(dv, dict) and "dataElement" in dv:
                de = dv["dataElement"]
                if de not in dv_by_de:
                    dv_by_de[de] = []
                dv_by_de[de].append(dv)

        # Check each rule
        for rule in self.rules:
            self._check_rule(rule, dv_by_de, result)

        return result

    def _check_rule(
        self,
        rule: Dict[str, Any],
        dv_by_de: Dict[str, List[Dict]],
        result: ValidationResult
    ) -> None:
        """Check a single cross-field rule."""
        condition = rule.get("if", {})
        action = rule.get("then", {})

        cond_de = condition.get("dataElement")
        cond_value = condition.get("value")

        if cond_de not in dv_by_de:
            return  # Condition field not present

        # Check if any value matches condition
        condition_met = any(
            str(dv.get("value")) == str(cond_value)
            for dv in dv_by_de[cond_de]
        )

        if not condition_met:
            return  # Condition not met, rule doesn't apply

        # Condition met, check action
        action_de = action.get("dataElement")
        if action_de not in dv_by_de:
            if action.get("required", False):
                result.add_error(f"Cross-field: when {cond_de}='{cond_value}', {action_de} is required but missing")
            return

        # Check enum constraint
        if "enum" in action:
            allowed = action["enum"]
            for dv in dv_by_de[action_de]:
                val = str(dv.get("value", ""))
                if val not in allowed:
                    result.add_error(
                        f"Cross-field: when {cond_de}='{cond_value}', {action_de} value '{val}' "
                        f"must be one of {allowed}"
                    )


class CustomValidator:
    """Executes custom validation functions."""

    def __init__(self):
        self.validators: Dict[str, Callable[[Dict[str, Any]], List[str]]] = {}

    def register(self, name: str, func: Callable[[Dict[str, Any]], List[str]]) -> None:
        """Register a custom validator function.

        Function signature: func(event) -> List[str] (empty list = valid)
        """
        self.validators[name] = func

    def unregister(self, name: str) -> None:
        """Unregister a custom validator."""
        self.validators.pop(name, None)

    def validate(self, event: Dict[str, Any]) -> ValidationResult:
        """Run all registered custom validators."""
        result = ValidationResult(is_valid=True)

        for name, func in self.validators.items():
            try:
                errors = func(event)
                for error in errors:
                    result.add_error(f"Custom validator '{name}': {error}")
            except Exception as e:
                result.add_error(f"Custom validator '{name}' raised exception: {e}")

        return result


class ValidationPipeline:
    """Orchestrates multiple validators."""

    def __init__(
        self,
        schema_validator: Optional[SchemaValidator] = None,
        quality_validator: Optional[DataQualityValidator] = None,
        cross_validator: Optional[CrossFieldValidator] = None,
        custom_validator: Optional[CustomValidator] = None,
        strict: bool = False
    ):
        self.schema_validator = schema_validator
        self.quality_validator = quality_validator
        self.cross_validator = cross_validator
        self.custom_validator = custom_validator
        self.strict = strict

    def validate(self, event: Dict[str, Any]) -> ValidationResult:
        """Run all validators and aggregate results."""
        result = ValidationResult(is_valid=True)

        # Schema validation
        if self.schema_validator:
            schema_result = self.schema_validator.validate(event)
            result.merge(schema_result)
            if self.strict and not schema_result.is_valid:
                return result  # Fail fast in strict mode

        # Data quality validation
        if self.quality_validator:
            quality_result = self.quality_validator.validate(event)
            result.merge(quality_result)
            if self.strict and not quality_result.is_valid:
                return result

        # Cross-field validation
        if self.cross_validator:
            cross_result = self.cross_validator.validate(event)
            result.merge(cross_result)
            if self.strict and not cross_result.is_valid:
                return result

        # Custom validation
        if self.custom_validator:
            custom_result = self.custom_validator.validate(event)
            result.merge(custom_result)

        return result


def load_validation_rules(path: str) -> Dict[str, Any]:
    """Load validation rules from JSON file."""
    default = {
        "schema": {},
        "quality": {},
        "cross_field": [],
        "custom": []
    }

    try:
        with open(path, 'r', encoding='utf-8') as f:
            loaded = json.load(f)
        # Merge with defaults
        for key in default:
            if key not in loaded:
                loaded[key] = default[key]
        return loaded
    except (FileNotFoundError, json.JSONDecodeError):
        return default


def create_validators_from_config(config: Dict[str, Any]) -> ValidationPipeline:
    """Create a ValidationPipeline from configuration dictionary."""
    # Schema validator
    schema_config = config.get("schema", {})
    required_fields = schema_config.get("required_fields")
    schema_validator = SchemaValidator(required_fields=required_fields)

    # Quality validator
    quality_rules = config.get("quality", {})
    quality_validator = DataQualityValidator(quality_rules) if quality_rules else None

    # Cross-field validator
    cross_rules = config.get("cross_field", [])
    cross_validator = CrossFieldValidator(cross_rules) if cross_rules else None

    # Custom validator (just registers, actual functions must be registered separately)
    custom_validator = CustomValidator()

    # Strict mode
    strict = config.get("strict", False)

    return ValidationPipeline(
        schema_validator=schema_validator,
        quality_validator=quality_validator,
        cross_validator=cross_validator,
        custom_validator=custom_validator,
        strict=strict
    )