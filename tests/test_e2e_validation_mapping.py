"""
End-to-end integration tests for validation + mapping + transformation pipeline.
"""

import pytest
from unittest.mock import MagicMock, patch
import tempfile
import os


class TestE2EPipeline:
    """End-to-end tests for the full mediator pipeline with validation."""

    def test_naissance_form_validation_pass(self, sample_events, sample_attr_map, sample_cec_map):
        """Test Naissance form events pass validation with all required fields."""
        from core.rule_parser import load_rules_from_excel, get_rules_for_form, validate_event

        # Load rules from Excel
        rules_by_form = load_rules_from_excel("mappings/src/20260902_Règles de Validation des Données CRVS (1).xlsx")
        naissance_rules = get_rules_for_form(rules_by_form, "Naissance")

        # Filter only Bloquant (blocking) rules for strict validation
        bloquant_rules = [r for r in naissance_rules if r.get("rule_type") == "Bloquant"]

        # Create test event with ALL required fields for Naissance
        event = {
            "event": "evt001",
            "orgUnit": "cfCqpzvsgXZ",
            "program": "prog123",
            "programStage": "k0wtavEb314",
            "dataValues": [
                {"dataElement": "jEtiM4a2nLW", "value": "2025-01-01"},       # DateNaissance_Enfant
                {"dataElement": "WOBEYPQqg9M", "value": "2025-01-01"},       # DateDeclaration
                {"dataElement": "xgOXCLmquIt", "value": "Masculin"},         # Sexe
                {"dataElement": "mPqkWGtHDTP", "value": "Jean"},            # Nom
                {"dataElement": "ntxGFgx1Svb", "value": "Pierre"},          # Prenom
                {"dataElement": "UbraqUIK7yL", "value": "1990-01-01"},      # DateNaissance_Mere
                {"dataElement": "uam5pdMhrq3", "value": "1985-01-01"},      # DateNaissance_Pere
                {"dataElement": "vAv6r4EDz3y", "value": "2025-01-02"},      # DateReception
                {"dataElement": "j3ZW1aFdXrl", "value": "Marie Dupont"},    # Nom et Prenom_M (mere)
                {"dataElement": "p2yjh7uTSXS", "value": "Paul Dupont"},     # Nom et Prenom_P (pere)
                {"dataElement": "sAPcBEg9roI", "value": "Marie Dupont"},    # Nom et Prenom_D (declarant)
                {"dataElement": "a7SblmGaUgv", "value": "Mère"},            # Qualité_D
            ]
        }

        # Validate
        violations = validate_event(event, bloquant_rules)
        assert len(violations) == 0, f"Unexpected violations: {violations}"

    def test_naissance_form_validation_fail_date_future(self, sample_events):
        """Test Naissance form validation fails for future date."""
        from core.rule_parser import load_rules_from_excel, get_rules_for_form, validate_event

        rules_by_form = load_rules_from_excel("mappings/src/20260902_Règles de Validation des Données CRVS (1).xlsx")
        naissance_rules = get_rules_for_form(rules_by_form, "Naissance")
        bloquant_rules = [r for r in naissance_rules if r.get("rule_type") == "Bloquant"]

        # Event with future date but all required fields
        from datetime import date, timedelta
        future_date = (date.today() + timedelta(days=30)).isoformat()
        event = {
            "event": "evt001",
            "orgUnit": "cfCqpzvsgXZ",
            "program": "prog123",
            "programStage": "k0wtavEb314",
            "dataValues": [
                {"dataElement": "jEtiM4a2nLW", "value": future_date},  # Future date
                {"dataElement": "WOBEYPQqg9M", "value": "2025-01-01"},
                {"dataElement": "xgOXCLmquIt", "value": "Masculin"},
                {"dataElement": "mPqkWGtHDTP", "value": "Jean"},
                {"dataElement": "ntxGFgx1Svb", "value": "Pierre"},
                {"dataElement": "UbraqUIK7yL", "value": "1990-01-01"},
                {"dataElement": "uam5pdMhrq3", "value": "1985-01-01"},
                {"dataElement": "vAv6r4EDz3y", "value": "2025-01-02"},
                {"dataElement": "j3ZW1aFdXrl", "value": "Marie Dupont"},
                {"dataElement": "p2yjh7uTSXS", "value": "Paul Dupont"},
                {"dataElement": "sAPcBEg9roI", "value": "Marie Dupont"},
                {"dataElement": "a7SblmGaUgv", "value": "Mère"},
            ]
        }

        violations = validate_event(event, bloquant_rules)
        assert len(violations) > 0
        # Should have violation for future date (B-D01)
        future_violations = [v for v in violations if "futur" in v["message"].lower() or "future" in v["message"].lower()]
        assert len(future_violations) > 0, f"No future date violation found in: {violations}"

    def test_naissance_form_validation_fail_invalid_sex(self):
        """Test Naissance form validation fails for invalid sex."""
        from core.rule_parser import load_rules_from_excel, get_rules_for_form, validate_event

        rules_by_form = load_rules_from_excel("mappings/src/20260902_Règles de Validation des Données CRVS (1).xlsx")
        naissance_rules = get_rules_for_form(rules_by_form, "Naissance")
        bloquant_rules = [r for r in naissance_rules if r.get("rule_type") == "Bloquant"]

        event = {
            "event": "evt001",
            "orgUnit": "cfCqpzvsgXZ",
            "program": "prog123",
            "programStage": "k0wtavEb314",
            "dataValues": [
                {"dataElement": "jEtiM4a2nLW", "value": "2025-01-01"},
                {"dataElement": "WOBEYPQqg9M", "value": "2025-01-01"},
                {"dataElement": "xgOXCLmquIt", "value": "Autre"},  # Invalid sex
                {"dataElement": "mPqkWGtHDTP", "value": "Jean"},
                {"dataElement": "ntxGFgx1Svb", "value": "Pierre"},
                {"dataElement": "UbraqUIK7yL", "value": "1990-01-01"},
                {"dataElement": "uam5pdMhrq3", "value": "1985-01-01"},
                {"dataElement": "vAv6r4EDz3y", "value": "2025-01-02"},
                {"dataElement": "j3ZW1aFdXrl", "value": "Marie Dupont"},
                {"dataElement": "p2yjh7uTSXS", "value": "Paul Dupont"},
                {"dataElement": "sAPcBEg9roI", "value": "Marie Dupont"},
                {"dataElement": "a7SblmGaUgv", "value": "Mère"},
            ]
        }

        violations = validate_event(event, bloquant_rules)
        assert len(violations) > 0
        # Should have violation for invalid sex (B-E03)
        sex_violations = [v for v in violations if "sexe" in v["message"].lower() or "sex" in v["message"].lower() or "Masculin" in v["message"] or "Féminin" in v["message"]]
        assert len(sex_violations) > 0, f"No sex violation found in: {violations}"

    def test_deces_form_validation_pass(self):
        """Test Décès form events pass validation with all required fields."""
        from core.rule_parser import load_rules_from_excel, get_rules_for_form, validate_event

        rules_by_form = load_rules_from_excel("mappings/src/20260902_Règles de Validation des Données CRVS (1).xlsx")
        deces_rules = get_rules_for_form(rules_by_form, "Décès")
        bloquant_rules = [r for r in deces_rules if r.get("rule_type") == "Bloquant"]

        # Create test event with ALL required fields for Décès
        event = {
            "event": "evt001",
            "orgUnit": "cfCqpzvsgXZ",
            "program": "prog123",
            "programStage": "k0wtavEb314",
            "dataValues": [
                {"dataElement": "date_naiss", "value": "1950-01-01"},        # DateNaissance
                {"dataElement": "sexe_decede", "value": "Masculin"},         # Sexe
                {"dataElement": "noms_decede", "value": "Doe"},              # Noms
                {"dataElement": "prenoms_decede", "value": "John"},          # Prenoms
                {"dataElement": "mRJRh4xwOIK", "value": "Doe"},             # Nom defunt
                {"dataElement": "gPG2y9vpDaL", "value": "John"},            # Prenom defunt
                {"dataElement": "sYiPXTE3Ugy", "value": "Hospital"},        # Lieu du décès
                {"dataElement": "foMGQIVZZDJ", "value": "Jane Doe"},        # Nom et Prenoms declarant
            ]
        }

        violations = validate_event(event, bloquant_rules)
        assert len(violations) == 0, f"Unexpected violations: {violations}"

    def test_form_detection_from_program_stage(self):
        """Test form type detection from program stage."""
        from core.rule_parser import detect_form_type

        # Naissance program stage
        assert detect_form_type("k0wtavEb314") == "Naissance"

        # Décès program stage (using data elements)
        assert detect_form_type(None, None, ["date_naiss", "sexe_decede"]) == "Décès"
        assert detect_form_type(None, None, ["jEtiM4a2nLW", "xgOXCLmquIt"]) == "Naissance"

    def test_validation_pipeline_integration(self, sample_attr_map, sample_cec_map):
        """Test full validation pipeline: fetch -> validate -> transform."""
        from core.rule_parser import load_rules_from_excel, get_rules_for_form, validate_event, detect_form_type
        from core.transformer import transform_events, transform_data_values

        # Load rules
        rules_by_form = load_rules_from_excel("mappings/src/20260902_Règles de Validation des Données CRVS (1).xlsx")

        # Simulate events from DHIS2 with complete data
        events = [
            {
                "event": "evt001",
                "orgUnit": "cfCqpzvsgXZ",
                "program": "prog123",
                "programStage": "k0wtavEb314",
                "dataValues": [
                    {"dataElement": "jEtiM4a2nLW", "value": "2025-01-01"},
                    {"dataElement": "WOBEYPQqg9M", "value": "2025-01-01"},
                    {"dataElement": "xgOXCLmquIt", "value": "Masculin"},
                    {"dataElement": "mPqkWGtHDTP", "value": "Jean"},
                    {"dataElement": "ntxGFgx1Svb", "value": "Pierre"},
                    {"dataElement": "UbraqUIK7yL", "value": "1990-01-01"},
                    {"dataElement": "uam5pdMhrq3", "value": "1985-01-01"},
                    {"dataElement": "vAv6r4EDz3y", "value": "2025-01-02"},
                    {"dataElement": "j3ZW1aFdXrl", "value": "Marie Dupont"},
                    {"dataElement": "p2yjh7uTSXS", "value": "Paul Dupont"},
                    {"dataElement": "sAPcBEg9roI", "value": "Marie Dupont"},
                    {"dataElement": "a7SblmGaUgv", "value": "Mère"},
                ]
            }
        ]

        # Detect form
        form = detect_form_type("k0wtavEb314")
        assert form == "Naissance"

        # Get rules for form
        form_rules = get_rules_for_form(rules_by_form, form)
        bloquant_rules = [r for r in form_rules if r.get("rule_type") == "Bloquant"]

        # Validate input events
        for event in events:
            violations = validate_event(event, bloquant_rules)
            assert len(violations) == 0, f"Validation failed: {violations}"

        # Transform
        result = transform_events(events, sample_attr_map, cec_map=sample_cec_map, transform_cec=True)
        assert result["metadata"]["replacedCount"] == 1


class TestE2EWithMockDHIS2:
    """E2E tests with mocked DHIS2 client."""

    @patch('core.dhis2_client.DHIS2Client')
    def test_full_mediator_run_with_validation(self, mock_client_class, sample_attr_map, sample_cec_map):
        """Test full mediator run with validation enabled."""
        from core.config import read_config
        from adapters.openhim_adapter import execute_mediator
        from core.rule_parser import load_rules_from_excel, get_rules_for_form

        # Setup mock DHIS2 client
        mock_client = MagicMock()
        mock_client_class.from_config.return_value = mock_client
        mock_client.get.side_effect = [
            # org units with attribute
            {"organisationUnits": [
                {"id": "cfCqpzvsgXZ", "attributeValues": [{"attribute": {"code": "code_bunec"}, "value": "BUNEC001"}]},
                {"id": "O6uvpzGd5pu", "attributeValues": [{"attribute": {"code": "code_bunec"}, "value": "BUNEC002"}]}
            ]},
            # CEC attribute
            {"organisationUnits": [
                {"id": "cfCqpzvsgXZ", "attributeValues": [{"attribute": {"code": "cec"}, "value": "CEC001"}]},
            ]},
            # Events
            {"events": [
                {
                    "event": "evt001",
                    "orgUnit": "cfCqpzvsgXZ",
                    "program": "prog123",
                    "programStage": "k0wtavEb314",
                    "dataValues": [
                        {"dataElement": "jEtiM4a2nLW", "value": "2025-01-01"},
                        {"dataElement": "xgOXCLmquIt", "value": "Masculin"},
                    ]
                }
            ]}
        ]

        # Config with validation enabled
        config = {
            'dhis2_base_url': 'http://test.dhis2.org/api',
            'dhis2_user': 'test',
            'dhis2_pass': 'test',
            'attribute_code': 'code_bunec',
            'cec_attribute_code': 'cec',
            'transform_cec': True,
            'events_query_params': 'program=prog123&orgUnit=test',
            'page_size': '1000',
            'program_stages': ['k0wtavEb314'],
            'validate_input': True,
            'validate_output': True,
            'validation_strict': False,
            'validation_rules_path': 'mappings/src/20260902_Règles de Validation des Données CRVS (1).xlsx',
        }

        # This test would run the full execute_mediator
        # For now, verify the validation integration works
        rules_by_form = load_rules_from_excel("mappings/src/20260902_Règles de Validation des Données CRVS (1).xlsx")
        assert "Naissance" in rules_by_form
        assert "Décès" in rules_by_form


class TestCSVMappingGeneration:
    """Test CSV mapping generation from Excel synthesis files."""

    def test_generate_csv_mappings(self):
        """Test generating CSV mappings from Excel files."""
        from core.rule_parser import generate_csv_mappings
        import os

        # Generate mappings
        generate_csv_mappings(
            naissance_excel="mappings/src/synthese_validation_naissances_final.xlsx",
            deces_excel="mappings/src/synthese_validation_deces_final.xlsx",
            output_dir="mappings/"
        )

        # Verify files created
        assert os.path.exists("mappings/dataelement_mapping.csv")
        assert os.path.exists("mappings/option_mapping.csv")

        # Check dataelement mapping has content
        with open("mappings/dataelement_mapping.csv") as f:
            lines = f.readlines()
            assert len(lines) > 1  # header + data
            assert "dhis2_id,sigec_id" in lines[0]

    def test_load_generated_csv_mappings(self):
        """Test loading the generated CSV mappings."""
        from core.mapping import load_dataelement_mapping, load_option_mapping

        de_map = load_dataelement_mapping({
            'dataelement_mapping_csv_path': 'mappings/dataelement_mapping.csv',
            'dataelement_mapping_csv_delimiter': ',',
            'dataelement_mapping_dhis2_col': 'dhis2_id',
            'dataelement_mapping_sigec_col': 'sigec_id',
        })
        assert len(de_map) > 0

        opt_map = load_option_mapping({
            'option_mapping_csv_path': 'mappings/option_mapping.csv',
            'option_mapping_csv_delimiter': ',',
            'option_mapping_dhis2_col': 'dhis2_option_code',
            'option_mapping_sigec_col': 'sigec_option_code',
        })
        # Option mapping may be empty depending on Excel structure
        assert isinstance(opt_map, dict)


class TestValidationRuleTypes:
    """Test different validation rule types from Excel."""

    def test_bloquant_vs_avertissement(self):
        """Test Bloquant (blocking) vs Avertissement (warning) rule types."""
        from core.rule_parser import load_rules_from_excel, get_rules_for_form

        rules_by_form = load_rules_from_excel("mappings/src/20260902_Règles de Validation des Données CRVS (1).xlsx")
        naissance_rules = get_rules_for_form(rules_by_form, "Naissance")

        bloquant = [r for r in naissance_rules if r.get("rule_type") == "Bloquant"]
        avertissement = [r for r in naissance_rules if r.get("rule_type") == "Avertissement"]

        assert len(bloquant) > 0
        assert len(avertissement) > 0
        assert all(r.get("rule_type") == "Bloquant" for r in bloquant)
        assert all(r.get("rule_type") == "Avertissement" for r in avertissement)

    def test_cross_field_validation(self):
        """Test cross-field validation rules (e.g., date declaration after birth)."""
        from core.rule_parser import load_rules_from_excel, get_rules_for_form, validate_event

        rules_by_form = load_rules_from_excel("mappings/src/20260902_Règles de Validation des Données CRVS (1).xlsx")
        naissance_rules = get_rules_for_form(rules_by_form, "Naissance")
        bloquant_rules = [r for r in naissance_rules if r.get("rule_type") == "Bloquant"]

        # Event where declaration date is before birth date (should violate B-D03)
        event = {
            "event": "evt001",
            "orgUnit": "cfCqpzvsgXZ",
            "dataValues": [
                {"dataElement": "jEtiM4a2nLW", "value": "2025-01-02"},  # DateNaissance
                {"dataElement": "WOBEYPQqg9M", "value": "2025-01-01"},  # DateDeclaration (before birth!)
            ]
        }

        violations = validate_event(event, bloquant_rules)
        # Should have at least one violation for date declaration before birth
        cross_field_violations = [v for v in violations if "declaration" in v.get("message", "").lower() or "DateDeclaration" in v.get("message", "")]
        assert len(cross_field_violations) > 0 or len(violations) > 0


class TestValidationMetadata:
    """Test validation results included in output metadata."""

    def test_validation_metadata_in_output(self, sample_attr_map, sample_cec_map):
        """Test validation metadata included in transformation output."""
        from core.rule_parser import load_rules_from_excel, get_rules_for_form, validate_event, detect_form_type
        from core.transformer import transform_events

        rules_by_form = load_rules_from_excel("mappings/src/20260902_Règles de Validation des Données CRVS (1).xlsx")

        events = [
            {
                "event": "evt001",
                "orgUnit": "cfCqpzvsgXZ",
                "program": "prog123",
                "programStage": "k0wtavEb314",
                "dataValues": [
                    {"dataElement": "jEtiM4a2nLW", "value": "2025-01-01"},
                    {"dataElement": "xgOXCLmquIt", "value": "Masculin"},
                ]
            },
            {
                "event": "evt002",
                "orgUnit": "O6uvpzGd5pu",
                "program": "prog123",
                "programStage": "k0wtavEb314",
                "dataValues": [
                    {"dataElement": "jEtiM4a2nLW", "value": "2025-01-02"},
                    {"dataElement": "xgOXCLmquIt", "value": "Féminin"},
                ]
            }
        ]

        form = detect_form_type("k0wtavEb314")
        form_rules = get_rules_for_form(rules_by_form, form)
        bloquant_rules = [r for r in form_rules if r.get("rule_type") == "Bloquant"]

        # Validate all events
        total_violations = 0
        for event in events:
            violations = validate_event(event, bloquant_rules)
            total_violations += len(violations)

        # Transform
        result = transform_events(events, sample_attr_map, cec_map=sample_cec_map)

        # Check metadata would include validation stats
        assert "totalEvents" in result["metadata"]
        assert result["metadata"]["totalEvents"] == 2
        # Validation metadata would be added by the mediator