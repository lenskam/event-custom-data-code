"""
Rule parser module for event-custom-data-code mediator.

Parses and evaluates validation rules from CRVS Excel files.
Supports conditions like:
- DateNaissance > today
- DateNaissance < 1900-01-01
- DateDeclaration < DateNaissance
- (DateDeclaration - DateNaissance) > 30 jours
- Sexe NOT IN (Masculin,Féminin)
- Nom == "" ou null
- NOT regex(^[0-9]+/[0-9]{2,4}$)
- DateNaissanceMere_precision = 'jour'
- A AND B AND C
"""

import re
import logging
from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional, Union

logger = logging.getLogger(__name__)


# =============================================================================
# Condition Parsing
# =============================================================================

def parse_condition(condition_str: str) -> Dict[str, Any]:
    """
    Parse a Condition_Technique string into a structured condition dict.

    Args:
        condition_str: Raw condition string from Excel

    Returns:
        Parsed condition dictionary
    """
    if not condition_str or not isinstance(condition_str, str):
        return {"type": "unknown", "raw": condition_str}

    condition_str = condition_str.strip()

    # Handle AND conditions first (split by AND)
    if " AND " in condition_str.upper():
        parts = re.split(r'\s+AND\s+', condition_str, flags=re.IGNORECASE)
        conditions = [parse_condition(part.strip()) for part in parts]
        return {"type": "and", "conditions": conditions}

    # Handle NOT regex: NOT regex(...) or !regex(...)
    not_regex_match = re.match(r'(?:NOT\s+|!)regex\((.+)\)$', condition_str, re.IGNORECASE)
    if not_regex_match:
        # Need to infer field name - will be set by caller
        return {
            "type": "regex",
            "field": "AUTO",  # placeholder
            "pattern": not_regex_match.group(1),
            "negate": True
        }

    # Handle regex (positive)
    regex_match = re.match(r'regex\((.+)\)$', condition_str, re.IGNORECASE)
    if regex_match:
        return {
            "type": "regex",
            "field": "AUTO",
            "pattern": regex_match.group(1),
            "negate": False
        }

    # Handle IS NULL OR empty with trim: field IS NULL OR trim(field) = ''
    # or: field IS NULL OR trim(field) = ''
    null_trim_match = re.match(r'^(\w+)\s+IS\s+NULL\s+OR\s+trim\(\s*\1\s*\)\s*=\s*["\']?["\']?\s*$', condition_str, re.IGNORECASE)
    if null_trim_match:
        return {
            "type": "is_null_or_empty",
            "field": null_trim_match.group(1)
        }

    # Handle IS NULL OR empty: field == "" ou null
    null_match = re.match(r'^(\w+)\s*==\s*["\']?["\']?\s*ou\s+null$', condition_str, re.IGNORECASE)
    if null_match:
        return {
            "type": "is_null_or_empty",
            "field": null_match.group(1)
        }

    # Handle "Présence du champ" - field presence
    presence_match = re.match(r'Pr.sence\s+du\s+champ', condition_str, re.IGNORECASE)
    if presence_match:
        return {
            "type": "field_presence",
            "field": "AUTO"  # will be set by caller
        }

    # Handle NOT IN with reference table: field NOT IN Referentiel
    not_in_ref_match = re.match(r'^(\w+)\s+NOT\s+IN\s+Referentiel', condition_str, re.IGNORECASE)
    if not_in_ref_match:
        return {
            "type": "not_in_referentiel",
            "field": not_in_ref_match.group(1)
        }

    # Handle NOT IN with explicit list: field NOT IN (val1,val2,...)
    not_in_list_match = re.match(r'^(\w+)\s+NOT\s+IN\s*\((.+)\)$', condition_str, re.IGNORECASE)
    if not_in_list_match:
        values = [v.strip().strip('"\'') for v in not_in_list_match.group(2).split(',')]
        return {
            "type": "not_in",
            "field": not_in_list_match.group(1),
            "values": values
        }

    # Handle complex OR conditions with NOT IN list
    # e.g., "field IS NULL OR trim(field) = '' OR field NOT IN (val1,val2)"
    or_condition_match = re.match(r'^(\w+)\s+IS\s+NULL\s+OR\s+trim\(\s*\1\s*\)\s*=\s*["\']?["\']?\s*OR\s+\1\s+NOT\s+IN\s*\((.+)\)$', condition_str, re.IGNORECASE)
    if or_condition_match:
        values = [v.strip().strip('"\'') for v in or_condition_match.group(2).split(',')]
        return {
            "type": "or_null_empty_not_in",
            "field": or_condition_match.group(1),
            "values": values
        }

    # Handle Qualite NOT IN ListeAutorisee
    qualite_not_in_match = re.match(r'^(\w+)\s+NOT\s+IN\s+ListeAutorisee', condition_str, re.IGNORECASE)
    if qualite_not_in_match:
        return {
            "type": "not_in_referentiel",
            "field": qualite_not_in_match.group(1),
            "referentiel": "ListeAutorisee"
        }

    # Handle NOT IN: field NOT IN (val1,val2,...)
    not_in_match = re.match(r'^(\w+)\s+NOT\s+IN\s*\((.+)\)$', condition_str, re.IGNORECASE)
    if not_in_match:
        values = [v.strip().strip('"\'') for v in not_in_match.group(2).split(',')]
        return {
            "type": "not_in",
            "field": not_in_match.group(1),
            "values": values
        }

    # Handle IN: field IN (val1,val2,...)
    in_match = re.match(r'^(\w+)\s+IN\s*\((.+)\)$', condition_str, re.IGNORECASE)
    if in_match:
        values = [v.strip().strip('"\'') for v in in_match.group(2).split(',')]
        return {
            "type": "in",
            "field": in_match.group(1),
            "values": values
        }

    # Handle arithmetic comparison: (field1 - field2) > 30 jours
    arithmetic_match = re.match(r'^\((\w+)\s*-\s*(\w+)\)\s*([<>]=?|==)\s*(\d+)\s*(jours?|days?)?$', condition_str, re.IGNORECASE)
    if arithmetic_match:
        return {
            "type": "comparison",
            "left": {
                "type": "arithmetic",
                "left": arithmetic_match.group(1),
                "operator": "-",
                "right": arithmetic_match.group(2)
            },
            "operator": arithmetic_match.group(3),
            "right": int(arithmetic_match.group(4)),
            "right_unit": arithmetic_match.group(5) or "jours"
        }

    # Handle simple comparisons: field op value
    # field > today
    # field < 1900-01-01
    # field1 < field2
    # field = 'value'
    comparison_match = re.match(r'^(\w+)\s*([<>]=?|==|!=|=)\s*(.+)$', condition_str)
    if comparison_match:
        left = comparison_match.group(1)
        operator = comparison_match.group(2)
        right_raw = comparison_match.group(3).strip()

        # Determine right side type
        right_type = "value"
        right_value = right_raw

        # Check for 'today'
        if right_raw.lower() == 'today':
            right_type = "today"
            right_value = "today"
        # Check for date literal
        elif re.match(r'^\d{4}-\d{2}-\d{2}$', right_raw):
            right_type = "date"
            right_value = right_raw
        # Check for quoted string
        elif right_raw.startswith("'") and right_raw.endswith("'"):
            right_type = "string"
            right_value = right_raw[1:-1]
        # Check for field reference
        elif re.match(r'^\w+$', right_raw):
            right_type = "field"
            right_value = right_raw
        # Check for number
        elif re.match(r'^\d+$', right_raw):
            right_type = "number"
            right_value = int(right_raw)

        return {
            "type": "comparison",
            "left": left,
            "operator": operator,
            "right": right_value,
            "right_type": right_type
        }

    return {"type": "unknown", "raw": condition_str}


def set_condition_field(condition: Dict[str, Any], field_name: str) -> Dict[str, Any]:
    """Set the field name in a condition to the DE UID for event data lookup."""
    # Always override the field with the DE UID for event data lookup
    condition["field"] = field_name
    # Also update 'left' field in comparison conditions
    if condition.get("type") == "comparison" and "left" in condition:
        condition["left"] = field_name
    if condition.get("type") == "and":
        for sub in condition.get("conditions", []):
            set_condition_field(sub, field_name)
    return condition


# =============================================================================
# Condition Evaluation
# =============================================================================

def _get_field_value(event: Dict[str, Any], field_name: str) -> Any:
    """Extract field value from event dataValues."""
    # First check if it's in dataValues
    for dv in event.get("dataValues", []):
        if dv.get("dataElement") == field_name:
            return dv.get("value")
    # Then check top-level
    return event.get(field_name)


def _parse_date(value: str) -> Optional[date]:
    """Parse date string to date object."""
    if not value:
        return None
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%Y%m%d", "%d-%m-%Y"):
        try:
            return datetime.strptime(value, fmt).date()
        except ValueError:
            continue
    return None


def _parse_datetime(value: str) -> Optional[datetime]:
    """Parse datetime string."""
    if not value:
        return None
    for fmt in ("%Y-%m-%dT%H:%M:%S.%f", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S"):
        try:
            return datetime.strptime(value, fmt)
        except ValueError:
            continue
    return _parse_date(value)


def evaluate_condition(condition: Dict[str, Any], event: Dict[str, Any]) -> bool:
    """
    Evaluate a parsed condition against event data.

    Returns:
        True if condition is violated (validation fails), False if ok
    """
    ctype = condition.get("type")

    if ctype == "comparison":
        return _evaluate_comparison(condition, event)
    elif ctype == "not_in":
        return _evaluate_not_in(condition, event)
    elif ctype == "in":
        return _evaluate_in(condition, event)
    elif ctype == "is_null_or_empty":
        return _evaluate_is_null_or_empty(condition, event)
    elif ctype == "regex":
        return _evaluate_regex(condition, event)
    elif ctype == "and":
        return _evaluate_and(condition, event)
    elif ctype == "field_presence":
        return _evaluate_field_presence(condition, event)
    elif ctype == "not_in_referentiel":
        return _evaluate_not_in_referentiel(condition, event)
    elif ctype == "or_null_empty_not_in":
        return _evaluate_or_null_empty_not_in(condition, event)
    else:
        logger.warning(f"Unknown condition type: {ctype}")
        return False


def _evaluate_or_null_empty_not_in(condition: Dict[str, Any], event: Dict[str, Any]) -> bool:
    """Evaluate OR condition: field is null/empty OR field NOT IN list."""
    field = condition.get("field")
    values = condition.get("values", [])

    val = _get_field_value(event, field)

    # Check if null or empty
    if val is None:
        return True
    if isinstance(val, str) and val.strip() == "":
        return True

    # Check if not in list
    return str(val) not in [str(v) for v in condition.get("values", [])]


def _evaluate_comparison(condition: Dict[str, Any], event: Dict[str, Any]) -> bool:
    """Evaluate comparison condition."""
    left_field = condition.get("left")
    operator = condition.get("operator")
    right = condition.get("right")
    right_type = condition.get("right_type", "value")

    # Get left value
    if isinstance(left_field, dict) and left_field.get("type") == "arithmetic":
        # Arithmetic expression: (field1 - field2)
        left_val = _evaluate_arithmetic(left_field, event)
    else:
        left_val = _get_field_value(event, left_field)

    # Get right value
    if right_type == "today":
        right_val = date.today()
    elif right_type == "date":
        right_val = _parse_date(right)
    elif right_type == "field":
        right_val = _get_field_value(event, right)
    elif right_type == "number":
        right_val = right
    else:
        right_val = right

    # Handle None values
    if left_val is None or right_val is None:
        return False  # Can't evaluate, assume ok

    # Parse dates if needed
    if isinstance(left_val, str) and isinstance(right_val, (date, datetime)):
        left_val = _parse_date(left_val)
    if isinstance(right_val, str) and isinstance(left_val, (date, datetime)):
        right_val = _parse_date(right_val)

    # Convert to comparable types
    try:
        if isinstance(left_val, date) and isinstance(right_val, date):
            pass  # Already comparable
        elif isinstance(left_val, datetime) and isinstance(right_val, datetime):
            pass
        elif isinstance(left_val, (int, float)) and isinstance(right_val, (int, float)):
            pass
        else:
            # String comparison
            left_val = str(left_val)
            right_val = str(right_val)
    except:
        return False

    # Evaluate
    if operator == ">":
        return left_val > right_val
    elif operator == "<":
        return left_val < right_val
    elif operator == ">=":
        return left_val >= right_val
    elif operator == "<=":
        return left_val <= right_val
    elif operator == "==":
        return left_val == right_val
    elif operator == "!=":
        return left_val != right_val

    return False


def _evaluate_arithmetic(arith: Dict[str, Any], event: Dict[str, Any]) -> Optional[int]:
    """Evaluate arithmetic expression (field1 - field2) returning days difference."""
    left_field = arith.get("left")
    right_field = arith.get("right")
    operator = arith.get("operator", "-")

    left_val = _get_field_value(event, left_field)
    right_val = _get_field_value(event, right_field)

    if left_val is None or right_val is None:
        return None

    left_date = _parse_date(left_val)
    right_date = _parse_date(right_val)

    if left_date is None or right_date is None:
        return None

    if operator == "-":
        delta = left_date - right_date
        return delta.days

    return None


def _evaluate_not_in(condition: Dict[str, Any], event: Dict[str, Any]) -> bool:
    """Evaluate NOT IN condition."""
    field = condition.get("field")
    values = condition.get("values", [])

    val = _get_field_value(event, field)
    if val is None:
        return False

    return str(val) not in [str(v) for v in values]


def _evaluate_in(condition: Dict[str, Any], event: Dict[str, Any]) -> bool:
    """Evaluate IN condition."""
    field = condition.get("field")
    values = condition.get("values", [])

    val = _get_field_value(event, field)
    if val is None:
        return False

    return str(val) in [str(v) for v in values]


def _evaluate_is_null_or_empty(condition: Dict[str, Any], event: Dict[str, Any]) -> bool:
    """Evaluate null/empty check."""
    field = condition.get("field")
    val = _get_field_value(event, field)

    if val is None:
        return True
    if isinstance(val, str) and val.strip() == "":
        return True
    return False


def _evaluate_regex(condition: Dict[str, Any], event: Dict[str, Any]) -> bool:
    """Evaluate regex condition."""
    field = condition.get("field")
    pattern = condition.get("pattern")
    negate = condition.get("negate", False)

    val = _get_field_value(event, field)
    if val is None:
        return False

    match = re.match(pattern, str(val))
    matched = match is not None

    return not matched if negate else not matched  # violation if NOT matching (when negate=True)


def _evaluate_and(condition: Dict[str, Any], event: Dict[str, Any]) -> bool:
    """Evaluate AND condition (all must be violated for overall violation)."""
    conditions = condition.get("conditions", [])

    for sub_condition in conditions:
        if not evaluate_condition(sub_condition, event):
            return False  # All must be true for AND violation
    return True


def _evaluate_field_presence(condition: Dict[str, Any], event: Dict[str, Any]) -> bool:
    """Evaluate field presence condition (violation if field is missing/empty)."""
    field = condition.get("field")
    val = _get_field_value(event, field)

    if val is None:
        return True
    if isinstance(val, str) and val.strip() == "":
        return True
    return False


def _evaluate_not_in_referentiel(condition: Dict[str, Any], event: Dict[str, Any]) -> bool:
    """Evaluate NOT IN Referentiel condition.

    This checks if a value is not in a reference table. Since we don't have
    access to the referentiel tables, we treat this as a warning-level check
    that always passes (no violation) but could be extended to check against
    a provided referentiel dataset.
    """
    # For now, treat as pass (no violation) since we don't have referentiel data
    # In a full implementation, this would check against a provided referentiel
    return False


# =============================================================================
# Excel Loading
# =============================================================================

def load_rules_from_excel(filepath: str) -> Dict[str, List[Dict]]:
    """
    Load validation rules from Excel file.

    Returns:
        Dict with form names as keys, list of rule dicts as values
    """
    try:
        import pandas as pd
    except ImportError:
        logger.error("pandas required for Excel loading")
        return {}

    rules_by_form = {}

    try:
        xls = pd.ExcelFile(filepath)
        for sheet_name in xls.sheet_names:
            df = pd.read_excel(xls, sheet_name=sheet_name)

            # Normalize column names
            df.columns = [c.strip() for c in df.columns]

            for _, row in df.iterrows():
                form = str(row.get("Formulaire", "")).strip()
                if not form or form.lower() == "nan":
                    continue

                rule = {
                    "id": str(row.get("ID_Regle", "")).strip(),
                    "form": form,
                    "field": str(row.get("Champ", "")).strip(),
                    "data_element_uid": str(row.get("Code_DataElement", "")).strip(),
                    "rule_type": str(row.get("Type_Regle", "")).strip(),  # Bloquant/Avertissement
                    "description": str(row.get("Description", "")).strip(),
                    "condition_raw": str(row.get("Condition_Technique", "")).strip(),
                    "message": str(row.get("Message_Erreur", "")).strip(),
                    "reference": str(row.get("Reference_Legale", "")).strip(),
                    "validated": str(row.get("Validé", "")).strip() if "Validé" in row else ""
                }

                # Parse condition
                condition_raw = rule["condition_raw"]
                if condition_raw and condition_raw.lower() != "nan":
                    parsed = parse_condition(condition_raw)
                    # Set field name to the DE UID (used for lookup in event dataValues)
                    if rule["data_element_uid"] and rule["data_element_uid"].lower() != "nan":
                        parsed = set_condition_field(parsed, rule["data_element_uid"])
                    rule["condition"] = parsed
                else:
                    rule["condition"] = {"type": "unknown", "raw": condition_raw}

                # Only add if we have a data element UID
                if rule["data_element_uid"] and rule["data_element_uid"].lower() != "nan":
                    if form not in rules_by_form:
                        rules_by_form[form] = []
                    rules_by_form[form].append(rule)

    except Exception as e:
        logger.error(f"Failed to load rules from {filepath}: {e}")

    return rules_by_form


def get_rules_for_form(rules_by_form: Dict[str, List[Dict]], form: str) -> List[Dict]:
    """Get rules for a specific form type."""
    return rules_by_form.get(form, [])


def validate_event(event: Dict[str, Any], rules: List[Dict]) -> List[Dict]:
    """
    Validate an event against a list of rules.

    Returns:
        List of violations with rule info and message
    """
    violations = []

    for rule in rules:
        condition = rule.get("condition", {})
        if condition.get("type") == "unknown":
            continue

        violated = evaluate_condition(condition, event)

        if violated:
            violations.append({
                "rule_id": rule.get("id"),
                "rule_type": rule.get("rule_type"),  # Bloquant/Avertissement
                "field": rule.get("field"),
                "data_element_uid": rule.get("data_element_uid"),
                "message": rule.get("message"),
                "description": rule.get("description"),
                "reference": rule.get("reference")
            })

    return violations


# =============================================================================
# Mapping Loading from Excel
# =============================================================================

def load_dataelement_mapping_from_excel(filepath: str) -> Dict[str, str]:
    """
    Load DataElement mappings from synthesis Excel (Correspondances validées sheet).

    Returns:
        Dict mapping DHIS2 data element UID -> SIGEC column name
    """
    try:
        import pandas as pd
    except ImportError:
        return {}

    mapping = {}

    try:
        xls = pd.ExcelFile(filepath)
        if "Correspondances validées" not in xls.sheet_names:
            return {}

        # Header is at row 3 (0-indexed), so use header=3
        df = pd.read_excel(xls, sheet_name="Correspondances validées", header=3)

        # Columns: DHIS2 source (data element), Description, Colonne déclaration DHIS2, Colonne SIGEC, ...
        for _, row in df.iterrows():
            dhis2_source = str(row.get("DHIS2 source (data element)", "")).strip()
            sigec_col = str(row.get("Colonne SIGEC", "")).strip()

            if dhis2_source and dhis2_source.lower() != "nan" and sigec_col and sigec_col.lower() != "nan":
                # Extract UID from DHIS2 source (format: "CRVS_Birth_Field  UID")
                # or use the UID directly if it's just the UID
                parts = dhis2_source.split()
                uid = parts[-1] if len(parts) > 1 else dhis2_source

                # Validate UID format (11 chars alphanumeric)
                if len(uid) == 11 and uid.isalnum():
                    mapping[uid] = sigec_col

    except Exception as e:
        logger.error(f"Failed to load dataelement mapping from {filepath}: {e}")

    return mapping


def load_option_mapping_from_excel(filepath: str) -> Dict[str, str]:
    """
    Load Option/Conversion mappings from synthesis Excel (Conversions sheet).

    Returns:
        Dict mapping DHIS2 option value -> SIGEC code
    """
    try:
        import pandas as pd
    except ImportError:
        return {}

    mapping = {}

    try:
        xls = pd.ExcelFile(filepath)
        if "Conversions" not in xls.sheet_names:
            return {}

        # Read without header to handle multiple tables
        df = pd.read_excel(xls, sheet_name="Conversions", header=None)

        current_sigec_col = None
        current_dhis2_col = None

        for i in range(len(df)):
            row = df.iloc[i]
            vals = [str(v).strip() for v in row if pd.notna(v)]
            if not vals:
                continue

            # Check for mapping header row (has DHIS2 source, Colonne table DHIS2, Colonne SIGEC)
            if len(vals) >= 3 and "DHIS2 source" in vals[0] and "Colonne table DHIS2" in vals[1] and "Colonne SIGEC" in vals[2]:
                # Next row has the mapping info
                if i + 1 < len(df):
                    next_row = df.iloc[i + 1]
                    next_vals = [str(v).strip() for v in next_row if pd.notna(v)]
                    if len(next_vals) >= 3:
                        current_dhis2_col = next_vals[1]  # Colonne table DHIS2
                        current_sigec_col = next_vals[2]  # Colonne SIGEC
                continue

            # Check for value header row
            if len(vals) >= 3 and "Valeur possible DHIS2" in vals[0] and "Code SIGEC FR" in vals[2]:
                continue

            # Check for title rows (numbered sections)
            if len(vals) >= 1 and re.match(r'^\d+\.\s', vals[0]):
                continue

            # Check for data rows with DHIS2 value and SIGEC code
            # Expected: Valeur possible DHIS2, Libellé DHIS2, Code SIGEC FR, ...
            if len(vals) >= 3:
                dh_value = vals[0]
                sigec_code = vals[2]

                if dh_value and dh_value.lower() != "nan" and sigec_code and sigec_code.lower() != "nan":
                    # Skip header-like rows
                    if dh_value.lower() in ("valeur possible dhis2", "code sigec fr"):
                        continue
                    if sigec_code.lower() in ("code sigec fr", "libellé sigec fr"):
                        continue

                    # Create composite key
                    key = f"{current_sigec_col}:{dh_value}" if current_sigec_col else dh_value
                    mapping[key] = sigec_code

    except Exception as e:
        logger.error(f"Failed to load option mapping from {filepath}: {e}")

    return mapping


def generate_csv_mappings(
    naissance_excel: str,
    deces_excel: str,
    output_dir: str = "mappings/"
) -> None:
    """
    Generate CSV mapping files from Excel synthesis files.

    Creates:
    - dataelement_mapping.csv (DHIS2 UID -> SIGEC column)
    - option_mapping.csv (DHIS2 option value -> SIGEC code)
    """
    import os
    os.makedirs(output_dir, exist_ok=True)

    # Load mappings from both files
    de_mapping = {}
    de_mapping.update(load_dataelement_mapping_from_excel(naissance_excel))
    de_mapping.update(load_dataelement_mapping_from_excel(deces_excel))

    opt_mapping = {}
    opt_mapping.update(load_option_mapping_from_excel(naissance_excel))
    opt_mapping.update(load_option_mapping_from_excel(deces_excel))

    # Write dataelement_mapping.csv
    de_csv_path = os.path.join(output_dir, "dataelement_mapping.csv")
    with open(de_csv_path, 'w', encoding='utf-8') as f:
        f.write("dhis2_id,sigec_id\n")
        for dhis2_id, sigec_id in sorted(de_mapping.items()):
            f.write(f"{dhis2_id},{sigec_id}\n")

    # Write option_mapping.csv
    opt_csv_path = os.path.join(output_dir, "option_mapping.csv")
    with open(opt_csv_path, 'w', encoding='utf-8') as f:
        f.write("dhis2_option_code,sigec_option_code\n")
        for opt_key, sigec_code in sorted(opt_mapping.items()):
            f.write(f"{opt_key},{sigec_code}\n")

    logger.info(f"Generated {len(de_mapping)} dataelement mappings to {de_csv_path}")
    logger.info(f"Generated {len(opt_mapping)} option mappings to {opt_csv_path}")


# =============================================================================
# Form Detection
# =============================================================================

# Known program stage UIDs for Naissance and Décès
NAISSANCE_PROGRAM_STAGES = {
    "k0wtavEb314",  # Example from existing config
    # Add more as discovered
}

DECES_PROGRAM_STAGES = {
    # Add death program stage UIDs
}

NAISSANCE_DATA_ELEMENTS = {
    "jEtiM4a2nLW", "WOBEYPQqg9M", "UbraqUIK7yL", "uam5pdMhrq3",
    "vAv6r4EDz3y", "mPqkWGtHDTP", "ntxGFgx1Svb", "xgOXCLmquIt",
    "pFqkWGtHDTP", "CRVS_Birth"
}

DECES_DATA_ELEMENTS = {
    "date_naiss", "sexe_decede", "noms_declarant", "prenoms_decede",
    "profession_decede", "domicile_decede", "date_deces", "lieu_deces",
    "CRVS_Death"
}


def detect_form_type(
    program_stage: Optional[str] = None,
    program: Optional[str] = None,
    data_element_uids: Optional[List[str]] = None
) -> str:
    """
    Detect form type (Naissance or Décès) from event context.

    Priority:
    1. Program stage UID
    2. Program UID
    3. Data element UIDs present in event
    """
    # Check program stage
    if program_stage:
        if program_stage in NAISSANCE_PROGRAM_STAGES:
            return "Naissance"
        if program_stage in DECES_PROGRAM_STAGES:
            return "Décès"

    # Check data elements
    if data_element_uids:
        naissance_count = sum(1 for uid in data_element_uids if uid in NAISSANCE_DATA_ELEMENTS)
        deces_count = sum(1 for uid in data_element_uids if uid in DECES_DATA_ELEMENTS)

        if naissance_count > deces_count:
            return "Naissance"
        elif deces_count > naissance_count:
            return "Décès"

    # Default to Naissance
    return "Naissance"


def get_data_elements_from_event(event: Dict[str, Any]) -> List[str]:
    """Extract data element UIDs from event dataValues."""
    uids = []
    for dv in event.get("dataValues", []):
        de = dv.get("dataElement")
        if de:
            uids.append(de)
    return uids


# =============================================================================
# DHIS2 Validation
# =============================================================================

def validate_mappings_against_dhis2(
    client,
    mapping: Dict[str, str],
    metadata_type: str = "dataelement"
) -> Dict[str, Any]:
    """
    Validate mapping against DHIS2 API.

    Args:
        client: DHIS2Client instance
        mapping: Dict of DHIS2 UID -> target value
        metadata_type: 'dataelement', 'option', 'orgunit'

    Returns:
        Validation result with matched/unmatched counts
    """
    if not mapping:
        return {"valid": True, "matched": 0, "unmatched": 0, "details": []}

    uids = list(mapping.keys())
    matched = 0
    unmatched = 0
    details = []

    endpoint_map = {
        "dataelement": "dataElements",
        "option": "options",
        "orgunit": "organisationUnits"
    }

    endpoint = endpoint_map.get(metadata_type, "dataElements")

    # Fetch in batches
    batch_size = 50
    for i in range(0, len(uids), batch_size):
        batch = uids[i:i + batch_size]
        filter_str = ",".join(batch)

        try:
            result = client.get(endpoint, params={
                "filter": f"id:in:[{filter_str}]",
                "fields": "id,name,code",
                "paging": "false"
            })

            items = result.get(endpoint, [])
            found_uids = {item["id"] for item in items}

            for uid in batch:
                if uid in found_uids:
                    matched += 1
                    details.append({"uid": uid, "status": "found"})
                else:
                    unmatched += 1
                    details.append({"uid": uid, "status": "not_found"})

        except Exception as e:
            logger.error(f"DHIS2 validation error for batch: {e}")
            for uid in batch:
                unmatched += 1
                details.append({"uid": uid, "status": "error", "error": str(e)})

    return {
        "valid": unmatched == 0,
        "matched": matched,
        "unmatched": unmatched,
        "details": details
    }